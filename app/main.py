import logging
import tempfile
import os
from typing import Dict, Any
from urllib.parse import urlparse
import requests
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from pydantic import BaseModel, HttpUrl
import uvicorn
from datetime import datetime

from .services.ocr_service import OCRService
from .core.config import get_settings
from .core.logging import setup_logging

# Setup logging
setup_logging()
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="OCRFlux API",
    description="OCR processing service for PDF documents using ChatDOC's OCRFlux model",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Initialize services
settings = get_settings()
ocr_service = None


class PDFProcessRequest(BaseModel):
    pdf_url: HttpUrl
    options: Dict[str, Any] = {}


class HealthResponse(BaseModel):
    status: str
    timestamp: str
    service: str
    version: str
    gpu_available: bool = False
    model_ready: bool = False


class ModelInfoResponse(BaseModel):
    model_name: str
    model_path: str
    provider: str
    description: str
    supports_languages: str
    output_format: str
    gpu_required: bool
    min_gpu_memory: str
    model_downloaded: bool
    huggingface_repo: str
    auto_download: bool


class OCRResponse(BaseModel):
    success: bool
    message: str
    data: Dict[str, Any] = {}
    processing_time: float = 0.0


@app.on_event("startup")
async def startup_event():
    """Initialize OCR service on startup"""
    global ocr_service
    
    logger.info("Starting OCRFlux API service...")
    
    try:
        # Initialize OCR service (this will download model if needed)
        ocr_service = OCRService()
        logger.info("OCRFlux service initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize OCRFlux service: {str(e)}")
        # Don't raise exception to allow health check to show the error
        ocr_service = None


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    # Check if GPU is available
    gpu_available = False
    try:
        import torch
        gpu_available = torch.cuda.is_available()
    except ImportError:
        pass
    
    # Check if OCR service is ready
    model_ready = ocr_service is not None
    
    status = "healthy" if (gpu_available and model_ready) else "degraded"
    
    return HealthResponse(
        status=status,
        timestamp=datetime.utcnow().isoformat(),
        service="OCRFlux-API",
        version="1.0.0",
        gpu_available=gpu_available,
        model_ready=model_ready
    )


@app.get("/model-info", response_model=ModelInfoResponse)
async def get_model_info():
    """Get information about the OCRFlux model"""
    if ocr_service is None:
        raise HTTPException(status_code=503, detail="OCRFlux service not initialized. Check startup logs.")
    
    try:
        model_info = ocr_service.get_model_info()
        return ModelInfoResponse(**model_info)
    except Exception as e:
        logger.error(f"Error getting model info: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error retrieving model information: {str(e)}")


@app.post("/process-pdf", response_model=OCRResponse)
async def process_pdf(request: PDFProcessRequest, background_tasks: BackgroundTasks):
    """
    Process a PDF from URL through OCRFlux and return the OCR results in Markdown format
    """
    if ocr_service is None:
        raise HTTPException(status_code=503, detail="OCRFlux service not initialized. Check startup logs.")
    
    start_time = datetime.utcnow()
    
    try:
        logger.info(f"Starting PDF processing for URL: {request.pdf_url}")
        
        # Validate URL
        parsed_url = urlparse(str(request.pdf_url))
        if not parsed_url.scheme in ['http', 'https']:
            raise HTTPException(status_code=400, detail="Invalid URL scheme. Only HTTP/HTTPS are supported.")
        
        # Download PDF
        pdf_content = await download_pdf(str(request.pdf_url))
        
        # Process PDF with OCRFlux
        ocr_result = await ocr_service.process_pdf(pdf_content, request.options)
        
        # Calculate processing time
        processing_time = (datetime.utcnow() - start_time).total_seconds()
        
        if ocr_result.get("success", False):
            message = "PDF processed successfully with OCRFlux"
            if ocr_result.get("summary", {}).get("has_fallbacks", False):
                fallback_count = ocr_result.get("summary", {}).get("fallback_pages", 0)
                message += f" ({fallback_count} pages had fallbacks)"
            
            logger.info(f"PDF processing completed in {processing_time:.2f} seconds")
            
            return OCRResponse(
                success=True,
                message=message,
                data=ocr_result,
                processing_time=processing_time
            )
        else:
            error_msg = ocr_result.get("error", "Unknown error occurred")
            logger.error(f"OCRFlux processing failed: {error_msg}")
            
            return OCRResponse(
                success=False,
                message=f"OCRFlux processing failed: {error_msg}",
                data=ocr_result,
                processing_time=processing_time
            )
        
    except Exception as e:
        processing_time = (datetime.utcnow() - start_time).total_seconds()
        logger.error(f"Error processing PDF: {str(e)}")
        
        return OCRResponse(
            success=False,
            message=f"Error processing PDF: {str(e)}",
            processing_time=processing_time
        )


async def download_pdf(url: str) -> bytes:
    """Download PDF from URL"""
    try:
        # Add headers to mimic browser request
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        response = requests.get(url, timeout=60, headers=headers)
        response.raise_for_status()
        
        # Check if content type is PDF
        content_type = response.headers.get('content-type', '').lower()
        if 'pdf' not in content_type:
            # Still try to process if extension suggests PDF
            if not url.lower().endswith('.pdf'):
                logger.warning(f"Content-Type is '{content_type}', but proceeding as URL ends with .pdf")
        
        # Validate file size
        content_length = len(response.content)
        if content_length > settings.max_pdf_size:
            raise HTTPException(
                status_code=413, 
                detail=f"PDF file too large: {content_length} bytes (max: {settings.max_pdf_size} bytes)"
            )
        
        logger.info(f"Downloaded PDF: {content_length} bytes")
        return response.content
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error downloading PDF: {str(e)}")
        raise HTTPException(status_code=400, detail=f"Failed to download PDF: {str(e)}")


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """Global exception handler"""
    logger.error(f"Unhandled exception: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"success": False, "message": "Internal server error", "detail": str(exc)}
    )


if __name__ == "__main__":
    # For development - use settings
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
        log_level="info"
    ) 