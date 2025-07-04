import logging
import tempfile
import os
import json
from typing import Dict, Any, List
from datetime import datetime
import requests
import subprocess
import shutil

from ..core.config import get_settings

logger = logging.getLogger(__name__)


class OCRService:
    """OCR service using official OCRFlux for processing PDF documents"""
    
    def __init__(self):
        self.settings = get_settings()
        self.model_path = self.settings.model_path
        self._validate_and_setup_model()
    
    def _validate_and_setup_model(self):
        """Validate that OCRFlux is properly installed and setup model"""
        try:
            # Check if ocrflux module is available
            import ocrflux
            logger.info("OCRFlux module found")
            
            # Check if model directory exists and has content
            if not os.path.exists(self.model_path) or not os.listdir(self.model_path):
                if self.settings.auto_download_model:
                    logger.info(f"Model not found at {self.model_path}. Attempting to download...")
                    self._download_model()
                else:
                    logger.warning(f"Model path {self.model_path} not found and auto-download is disabled.")
            else:
                logger.info(f"OCRFlux model found at {self.model_path}")
                
        except ImportError as e:
            logger.error(f"OCRFlux not installed: {str(e)}")
            raise RuntimeError("OCRFlux is not properly installed. Please use the official chatdoc/ocrflux Docker image.")
    
    def _download_model(self):
        """Download OCRFlux model from HuggingFace if not present"""
        try:
            logger.info(f"Downloading model {self.settings.huggingface_model_name} to {self.model_path}")
            
            # Create model directory if it doesn't exist
            os.makedirs(self.model_path, exist_ok=True)
            
            # Use huggingface_hub to download the model
            try:
                from huggingface_hub import snapshot_download
                
                # Download the model
                snapshot_download(
                    repo_id=self.settings.huggingface_model_name,
                    local_dir=self.model_path,
                    local_dir_use_symlinks=False,
                    resume_download=True
                )
                
                logger.info(f"Successfully downloaded model to {self.model_path}")
                
            except ImportError:
                logger.warning("huggingface_hub not available, trying git clone method")
                self._download_model_git()
                
        except Exception as e:
            logger.error(f"Failed to download model: {str(e)}")
            raise RuntimeError(f"Could not download OCRFlux model: {str(e)}")
    
    def _download_model_git(self):
        """Fallback method to download model using git"""
        try:
            # Remove empty directory if it exists
            if os.path.exists(self.model_path):
                shutil.rmtree(self.model_path)
            
            # Clone the model repository
            git_url = f"https://huggingface.co/{self.settings.huggingface_model_name}"
            
            logger.info(f"Cloning model from {git_url}")
            subprocess.run([
                "git", "clone", git_url, self.model_path
            ], check=True, capture_output=True, text=True)
            
            logger.info("Model downloaded successfully using git clone")
            
        except subprocess.CalledProcessError as e:
            logger.error(f"Git clone failed: {e.stderr}")
            raise RuntimeError(f"Failed to clone model repository: {e.stderr}")
    
    async def process_pdf(self, pdf_content: bytes, options: Dict[str, Any] = None) -> Dict[str, Any]:
        """Process PDF using OCRFlux and return markdown results"""
        if options is None:
            options = {}
        
        logger.info("Starting PDF processing with OCRFlux")
        
        # Validate PDF size
        if len(pdf_content) > self.settings.max_pdf_size:
            raise ValueError(f"PDF size exceeds maximum limit of {self.settings.max_pdf_size} bytes")
        
        # Create temporary workspace
        temp_dir = tempfile.mkdtemp(prefix="ocrflux_")
        workspace_dir = os.path.join(temp_dir, "workspace")
        os.makedirs(workspace_dir, exist_ok=True)
        
        try:
            # Save PDF to temporary file
            pdf_path = os.path.join(temp_dir, "input.pdf")
            with open(pdf_path, 'wb') as f:
                f.write(pdf_content)
            
            # Process PDF with OCRFlux
            results = await self._process_with_ocrflux(pdf_path, workspace_dir, options)
            
            logger.info(f"OCRFlux processing completed successfully")
            
            return results
            
        finally:
            # Clean up temporary files
            self._cleanup_temp_files(temp_dir)
    
    async def _process_with_ocrflux(self, pdf_path: str, workspace_dir: str, options: Dict[str, Any]) -> Dict[str, Any]:
        """Process PDF using OCRFlux inference API"""
        start_time = datetime.now()
        
        try:
            # Use OCRFlux direct inference API
            from vllm import LLM
            from ocrflux.inference import parse
            
            # Initialize LLM with OCRFlux model
            max_retries = options.get('max_page_retries', self.settings.max_page_retries)
            gpu_memory_utilization = options.get('gpu_memory_utilization', self.settings.gpu_memory_utilization)
            max_model_len = options.get('max_model_len', self.settings.max_model_len)
            
            logger.info(f"Initializing OCRFlux model from {self.model_path}")
            llm = LLM(
                model=self.model_path,
                gpu_memory_utilization=gpu_memory_utilization,
                max_model_len=max_model_len
            )
            
            # Parse the PDF
            logger.info(f"Parsing PDF: {pdf_path}")
            result = parse(llm, pdf_path, max_page_retries=max_retries)
            
            if result is None:
                raise RuntimeError("OCRFlux parsing failed - result is None")
            
            # Calculate processing time
            processing_time = (datetime.now() - start_time).total_seconds()
            
            # Format results to match our API response structure
            formatted_result = {
                "success": True,
                "document_text": result.get('document_text', ''),
                "metadata": {
                    "original_path": result.get('orig_path', pdf_path),
                    "num_pages": result.get('num_pages', 0),
                    "fallback_pages": result.get('fallback_pages', []),
                    "processing_method": "OCRFlux-3B"
                },
                "pages": self._format_page_texts(result.get('page_texts', {})),
                "summary": {
                    "total_pages": result.get('num_pages', 0),
                    "processed_pages": result.get('num_pages', 0) - len(result.get('fallback_pages', [])),
                    "fallback_pages": len(result.get('fallback_pages', [])),
                    "total_text_length": len(result.get('document_text', '')),
                    "processing_time": processing_time,
                    "has_fallbacks": len(result.get('fallback_pages', [])) > 0
                }
            }
            
            logger.info(f"Successfully processed {formatted_result['summary']['total_pages']} pages "
                       f"with {formatted_result['summary']['fallback_pages']} fallbacks")
            
            return formatted_result
            
        except Exception as e:
            logger.error(f"Error processing PDF with OCRFlux: {str(e)}")
            processing_time = (datetime.now() - start_time).total_seconds()
            
            return {
                "success": False,
                "error": str(e),
                "document_text": "",
                "metadata": {},
                "pages": [],
                "summary": {
                    "total_pages": 0,
                    "processed_pages": 0,
                    "fallback_pages": 0,
                    "total_text_length": 0,
                    "processing_time": processing_time,
                    "has_fallbacks": False
                }
            }
    
    def _format_page_texts(self, page_texts: Dict[str, str]) -> List[Dict[str, Any]]:
        """Format page texts from OCRFlux format to our API format"""
        pages = []
        
        for page_index, text in page_texts.items():
            try:
                page_num = int(page_index) + 1  # Convert to 1-based indexing
            except (ValueError, TypeError):
                page_num = len(pages) + 1
            
            pages.append({
                "page_number": page_num,
                "text": text,
                "format": "markdown",
                "text_length": len(text)
            })
        
        # Sort by page number
        pages.sort(key=lambda x: x["page_number"])
        return pages
    
    def _cleanup_temp_files(self, temp_dir: str):
        """Clean up temporary files and directories"""
        try:
            shutil.rmtree(temp_dir)
            logger.debug(f"Cleaned up temporary directory: {temp_dir}")
        except Exception as e:
            logger.warning(f"Failed to clean up temporary directory {temp_dir}: {str(e)}")
    
    def get_model_info(self) -> Dict[str, Any]:
        """Get information about the OCRFlux model"""
        try:
            model_exists = os.path.exists(self.model_path) and len(os.listdir(self.model_path)) > 0
        except (OSError, PermissionError):
            model_exists = False
        
        return {
            "model_name": "OCRFlux-3B",
            "model_path": self.model_path,
            "provider": "ChatDOC",
            "description": "OCRFlux is a state-of-the-art OCR model for document understanding",
            "supports_languages": "Multi-language support",
            "output_format": "Markdown",
            "gpu_required": True,
            "min_gpu_memory": "12GB",
            "model_downloaded": model_exists,
            "huggingface_repo": self.settings.huggingface_model_name,
            "auto_download": self.settings.auto_download_model
        } 