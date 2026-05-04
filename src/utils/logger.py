"""
日志工具模块
提供统一的日志记录功能
"""

import logging
import os
from pathlib import Path
from typing import Optional
import yaml


class Logger:
    """日志管理器"""
    
    _instances: dict = {}
    
    def __new__(cls, name: str = "multi-agent"):
        if name not in cls._instances:
            cls._instances[name] = super().__new__(cls)
        return cls._instances[name]
    
    def __init__(self, name: str = "multi-agent"):
        if hasattr(self, "_initialized"):
            return
        self._initialized = True
        self.logger = logging.getLogger(name)
        self._setup_logger()
    
    def _setup_logger(self):
        """设置日志配置"""
        # 尝试从config.yaml读取配置
        config_path = Path(__file__).parent.parent.parent / "config.yaml"
        if config_path.exists():
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    config = yaml.safe_load(f)
                    log_config = config.get('logging', {})
                    level = log_config.get('level', 'INFO')
                    log_format = log_config.get('format', 
                        '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
                    log_file = log_config.get('file', None)
            except Exception:
                level = 'INFO'
                log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
                log_file = None
        else:
            level = 'INFO'
            log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            log_file = None
        
        self.logger.setLevel(getattr(logging, level))
        
        # 控制台处理器
        console_handler = logging.StreamHandler()
        console_handler.setLevel(getattr(logging, level))
        console_handler.setFormatter(logging.Formatter(log_format))
        self.logger.addHandler(console_handler)
        
        # 文件处理器
        if log_file:
            log_path = Path(log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_path, encoding='utf-8')
            file_handler.setLevel(getattr(logging, level))
            file_handler.setFormatter(logging.Formatter(log_format))
            self.logger.addHandler(file_handler)
    
    @property
    def log(self) -> logging.Logger:
        """获取logger实例"""
        return self.logger
    
    def debug(self, msg: str, *args, **kwargs):
        self.logger.debug(msg, *args, **kwargs)
    
    def info(self, msg: str, *args, **kwargs):
        self.logger.info(msg, *args, **kwargs)
    
    def warning(self, msg: str, *args, **kwargs):
        self.logger.warning(msg, *args, **kwargs)
    
    def error(self, msg: str, *args, **kwargs):
        self.logger.error(msg, *args, **kwargs)
    
    def critical(self, msg: str, *args, **kwargs):
        self.logger.critical(msg, *args, **kwargs)


def get_logger(name: str = "multi-agent") -> Logger:
    """
    获取日志管理器实例
    
    Args:
        name: logger名称
        
    Returns:
        Logger实例
    """
    return Logger(name)


# 预定义的logger实例
default_logger = get_logger()
