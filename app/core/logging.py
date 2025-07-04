import logging
import sys
from typing import Optional
from .config import get_settings


def setup_logging(log_level: Optional[str] = None) -> None:
    """Setup logging configuration"""
    settings = get_settings()
    
    # Use provided log level or default from settings
    level = log_level or settings.log_level
    
    # Configure logging
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format=settings.log_format,
        handlers=[
            logging.StreamHandler(sys.stdout),
        ]
    )
    
    # Set specific logger levels
    logging.getLogger("uvicorn").setLevel(logging.INFO)
    logging.getLogger("uvicorn.access").setLevel(logging.INFO)
    logging.getLogger("fastapi").setLevel(logging.INFO)
    
    # Create main application logger
    logger = logging.getLogger("ocrflux")
    logger.setLevel(getattr(logging, level.upper()))
    
    logger.info(f"Logging configured with level: {level}")
    
    return logger 