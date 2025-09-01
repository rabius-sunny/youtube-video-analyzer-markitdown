from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from markitdown import MarkItDown
from pydantic import BaseModel
import logging
import tempfile
import os
from urllib.parse import urlparse, parse_qs, unquote
import re

app = FastAPI(title="MarkItDown FastAPI", description="Convert YouTube videos to Markdown")
md = MarkItDown()

class YouTubeRequest(BaseModel):
    url: str

def extract_video_id(url: str) -> str:
    """Extract YouTube video ID from URL"""
    patterns = [
        r'(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([^&\n?#]+)',
        r'youtube\.com\/v\/([^&\n?#]+)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    
    # Fallback: try to parse as query parameter
    parsed = urlparse(url)
    if parsed.hostname in ['www.youtube.com', 'youtube.com']:
        video_id = parse_qs(parsed.query).get('v')
        if video_id:
            return video_id[0]
    
    raise ValueError("Could not extract video ID from URL")

@app.get("/")
async def root():
    return {
        "message": "MarkItDown FastAPI is running", 
        "endpoints": {
            "analyze_youtube": "/analyze-youtube?url=YOUR_YOUTUBE_URL",
            "health": "/health",
            "legacy": "/youtube_url (POST)"
        },
        "example": "/analyze-youtube?url=https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    }

@app.get("/health")
async def health_check():
    return {"status": "healthy"}

@app.get("/analyze-youtube")
async def analyze_youtube_video(url: str = Query(..., description="YouTube video URL to convert to markdown")):
    """
    Analyze a YouTube video and download the markdown content as a file.
    
    Usage: GET /analyze-youtube?url=https://www.youtube.com/watch?v=VIDEO_ID
    """
    try:
        # Decode URL if it's encoded
        video_url = unquote(url)
        
        # Validate URL
        if not video_url.startswith(('http://', 'https://')):
            video_url = 'https://' + video_url
        
        # Validate that it's a YouTube URL
        if 'youtube.com' not in video_url and 'youtu.be' not in video_url:
            raise HTTPException(status_code=400, detail="Please provide a valid YouTube URL")
        
        # Extract video ID for filename
        try:
            video_id = extract_video_id(video_url)
        except ValueError:
            raise HTTPException(status_code=400, detail="Could not extract video ID from URL. Please check the YouTube URL format.")
        
        # Convert using MarkItDown
        result = md.convert(video_url)
        
        if not result.text_content:
            raise HTTPException(status_code=500, detail="Failed to extract content from video")
        
        # Create temporary file with markdown content
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False, encoding='utf-8') as temp_file:
            # Add metadata header
            content = f"# YouTube Video Transcript\n\n"
            if hasattr(result, 'title') and result.title:
                content += f"**Title:** {result.title}\n\n"
            content += f"**URL:** {video_url}\n\n"
            content += f"**Video ID:** {video_id}\n\n"
            content += "---\n\n"
            content += result.text_content
            
            temp_file.write(content)
            temp_file_path = temp_file.name
        
        # Generate filename
        title = getattr(result, 'title', '') or video_id
        safe_title = re.sub(r'[^\w\s-]', '', title)
        safe_title = re.sub(r'[-\s]+', '-', safe_title)
        filename = f"{safe_title[:50]}_{video_id}.md" if safe_title else f"youtube_{video_id}.md"
        
        # Return file response
        return FileResponse(
            path=temp_file_path,
            filename=filename,
            media_type='text/markdown',
            background=lambda: os.unlink(temp_file_path)  # Clean up temp file after response
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Error processing YouTube URL {video_url}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error processing video: {str(e)}")

@app.post("/youtube_url")
async def process_youtube_url(request: YouTubeRequest):
    """Legacy endpoint - returns JSON response"""
    try:
        result = md.convert(request.url)
        return {
            "status": "success",
            "markdown": result.text_content,
            "title": getattr(result, 'title', ''),
            # Note: metadata object doesn't exist in this version of markitdown
            "metadata": {
                "title": getattr(result, 'title', ''),
            }
        }
    except Exception as e:
        logging.error(f"Error processing URL {request.url}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))