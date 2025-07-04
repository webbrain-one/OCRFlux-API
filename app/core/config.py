import os
from functools import lru_cache
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings for OCRFlux service"""
    
    # App settings
    app_name: str = "OCRFlux-API"
    app_version: str = "1.0.0"
    debug: bool = False
    
    # Server settings
    host: str = "0.0.0.0"
    port: int = 8000
    
    # OCRFlux settings
    model_path: str = "/OCRFlux-3B"  # Path to OCRFlux model in container
    max_pdf_size: int = 100 * 1024 * 1024  # 100MB max file size for OCRFlux
    max_pages: int = 1000  # OCRFlux can handle more pages efficiently
    max_page_retries: int = 3  # Retry failed pages
    max_page_error_rate: float = 1/250  # Allowable failed page rate
    
    # Model download settings
    huggingface_model_name: str = "ChatDOC/OCRFlux-3B"
    auto_download_model: bool = True
    model_cache_dir: str = "/root/.cache/huggingface/hub"
    
    # GPU settings
    gpu_memory_utilization: float = 0.8  # GPU memory utilization for vLLM
    max_model_len: int = 8192  # Maximum context length
    
    # Request settings
    request_timeout: int = 600  # 10 minutes for OCRFlux processing
    max_concurrent_requests: int = 5  # Lower due to GPU memory constraints
    
    # Processing settings
    pages_per_group: int = 10  # Pages per processing group
    workers: int = 1  # Number of workers (GPU constrained)
    target_longest_image_dim: int = 1024  # Image dimension for processing
    skip_cross_page_merge: bool = False  # Enable cross-page merging by default
    
    # Logging settings
    log_level: str = "INFO"
    log_format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    
    # Temporary directory for processing
    temp_dir: str = "/tmp/ocrflux"
    
    # CORS settings
    cors_origins: list = ["*"]
    cors_methods: list = ["GET", "POST"]
    cors_headers: list = ["*"]
    
    # Model validation
    require_gpu: bool = True
    min_gpu_memory_gb: int = 12
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance"""
    return Settings() 