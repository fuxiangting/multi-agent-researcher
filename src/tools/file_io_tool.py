"""
FileIOTool - 文件读写工具
支持读取、写入文本文件
"""

import os
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from datetime import datetime

from ..utils.logger import get_logger

logger = get_logger("FileIOTool")


class FileIOTool:
    """
    文件读写工具
    提供安全的文件操作接口
    """
    
    # 允许的文件扩展名
    ALLOWED_EXTENSIONS = {
        '.txt', '.md', '.json', '.yaml', '.yml', 
        '.csv', '.log', '.py', '.js', '.html', '.css'
    }
    
    # 禁止访问的路径
    FORBIDDEN_PATHS = {
        '/etc', '/var', '/usr', '/bin', '/sbin', '/root',
        'C:\\Windows', 'C:\\Program Files',
        '.env', '.aws', '.ssh', '.git/credentials'
    }
    
    def __init__(
        self,
        base_dir: str = None,
        max_file_size: int = 10 * 1024 * 1024  # 10MB
    ):
        """
        初始化文件工具
        
        Args:
            base_dir: 允许操作的基础目录
            max_file_size: 最大文件大小(字节)
        """
        # 设置基础目录
        if base_dir:
            self.base_dir = Path(base_dir).resolve()
        else:
            self.base_dir = Path(__file__).parent.parent.parent / "output"
            self.base_dir.mkdir(parents=True, exist_ok=True)
        
        self.max_file_size = max_file_size
        logger.info(f"FileIOTool initialized with base_dir: {self.base_dir}")
    
    def _is_safe_path(self, path: Union[str, Path]) -> bool:
        """
        检查路径是否安全
        
        Args:
            path: 文件路径
            
        Returns:
            是否安全
        """
        try:
            resolved = Path(path).resolve()
            
            # 检查是否在基础目录下
            if not str(resolved).startswith(str(self.base_dir)):
                logger.warning(f"Path {path} is outside base directory")
                return False
            
            # 检查禁止的路径
            for forbidden in self.FORBIDDEN_PATHS:
                if forbidden in str(resolved):
                    logger.warning(f"Path contains forbidden pattern: {forbidden}")
                    return False
            
            return True
            
        except Exception as e:
            logger.error(f"Path validation error: {e}")
            return False
    
    def _is_allowed_extension(self, path: Union[str, Path]) -> bool:
        """检查文件扩展名是否允许"""
        ext = Path(path).suffix.lower()
        return ext in self.ALLOWED_EXTENSIONS
    
    def read(self, file_path: str, encoding: str = 'utf-8') -> str:
        """
        读取文件
        
        Args:
            file_path: 文件路径
            encoding: 编码格式
            
        Returns:
            文件内容
        """
        logger.info(f"Reading file: {file_path}")
        
        if not self._is_safe_path(file_path):
            return f"错误: 路径 {file_path} 不安全"
        
        try:
            path = Path(file_path)
            
            if not path.exists():
                return f"错误: 文件 {file_path} 不存在"
            
            if not path.is_file():
                return f"错误: {file_path} 不是文件"
            
            if path.stat().st_size > self.max_file_size:
                return f"错误: 文件过大 ({path.stat().st_size} bytes)"
            
            with open(path, 'r', encoding=encoding, errors='replace') as f:
                content = f.read()
            
            logger.info(f"Read {len(content)} characters from {file_path}")
            return content
            
        except PermissionError:
            logger.error(f"Permission denied: {file_path}")
            return f"错误: 无权读取 {file_path}"
        except UnicodeDecodeError:
            logger.error(f"Encoding error: {file_path}")
            return f"错误: 文件编码不支持"
        except Exception as e:
            logger.error(f"Read error: {e}")
            return f"错误: 读取失败 - {e}"
    
    def write(
        self, 
        file_path: str, 
        content: str, 
        encoding: str = 'utf-8',
        create_dirs: bool = True
    ) -> str:
        """
        写入文件
        
        Args:
            file_path: 文件路径
            content: 内容
            encoding: 编码格式
            create_dirs: 是否创建目录
            
        Returns:
            操作结果
        """
        logger.info(f"Writing to file: {file_path}")
        
        if not self._is_safe_path(file_path):
            return f"错误: 路径 {file_path} 不安全"
        
        try:
            path = Path(file_path)
            
            # 创建目录
            if create_dirs:
                path.parent.mkdir(parents=True, exist_ok=True)
            
            # 检查扩展名
            if not self._is_allowed_extension(path):
                return f"错误: 不支持的文件类型 {path.suffix}"
            
            with open(path, 'w', encoding=encoding) as f:
                f.write(content)
            
            logger.info(f"Wrote {len(content)} characters to {file_path}")
            return f"成功写入文件: {file_path}"
            
        except PermissionError:
            logger.error(f"Permission denied: {file_path}")
            return f"错误: 无权写入 {file_path}"
        except Exception as e:
            logger.error(f"Write error: {e}")
            return f"错误: 写入失败 - {e}"
    
    def append(self, file_path: str, content: str, encoding: str = 'utf-8') -> str:
        """
        追加内容到文件
        
        Args:
            file_path: 文件路径
            content: 追加内容
            encoding: 编码格式
            
        Returns:
            操作结果
        """
        if not self._is_safe_path(file_path):
            return f"错误: 路径 {file_path} 不安全"
        
        try:
            path = Path(file_path)
            
            # 确保目录存在
            path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(path, 'a', encoding=encoding) as f:
                f.write(content)
            
            logger.info(f"Appended {len(content)} characters to {file_path}")
            return f"成功追加到文件: {file_path}"
            
        except Exception as e:
            logger.error(f"Append error: {e}")
            return f"错误: 追加失败 - {e}"
    
    def read_json(self, file_path: str) -> Dict[str, Any]:
        """
        读取JSON文件
        
        Args:
            file_path: 文件路径
            
        Returns:
            解析后的JSON对象
        """
        content = self.read(file_path)
        
        if content.startswith("错误"):
            return {"error": content}
        
        try:
            return json.loads(content)
        except json.JSONDecodeError as e:
            logger.error(f"JSON parse error: {e}")
            return {"error": f"JSON解析失败: {e}"}
    
    def write_json(
        self, 
        file_path: str, 
        data: Any, 
        indent: int = 2
    ) -> str:
        """
        写入JSON文件
        
        Args:
            file_path: 文件路径
            data: 要写入的数据
            indent: 缩进
            
        Returns:
            操作结果
        """
        try:
            json_content = json.dumps(data, ensure_ascii=False, indent=indent)
            return self.write(file_path, json_content)
        except Exception as e:
            logger.error(f"JSON write error: {e}")
            return f"错误: JSON序列化失败 - {e}"
    
    def list_files(
        self, 
        directory: str = None, 
        pattern: str = "*",
        recursive: bool = False
    ) -> List[str]:
        """
        列出文件
        
        Args:
            directory: 目录路径
            pattern: 文件名模式
            recursive: 是否递归
            
        Returns:
            文件列表
        """
        directory = directory or str(self.base_dir)
        
        if not self._is_safe_path(directory):
            logger.warning(f"Directory not safe: {directory}")
            return []
        
        try:
            path = Path(directory)
            
            if not path.exists():
                return []
            
            if recursive:
                files = path.rglob(pattern)
            else:
                files = path.glob(pattern)
            
            return [str(f) for f in files if f.is_file()]
            
        except Exception as e:
            logger.error(f"List files error: {e}")
            return []
    
    def get_info(self, file_path: str) -> Dict[str, Any]:
        """
        获取文件信息
        
        Args:
            file_path: 文件路径
            
        Returns:
            文件信息字典
        """
        if not self._is_safe_path(file_path):
            return {"error": "Path not safe"}
        
        try:
            path = Path(file_path)
            
            if not path.exists():
                return {"error": "File not found"}
            
            stat = path.stat()
            
            return {
                "path": str(path),
                "name": path.name,
                "size": stat.st_size,
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                "created": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                "is_file": path.is_file(),
                "is_dir": path.is_dir()
            }
            
        except Exception as e:
            logger.error(f"Get info error: {e}")
            return {"error": str(e)}
    
    def ensure_dir(self, directory: str) -> str:
        """
        确保目录存在
        
        Args:
            directory: 目录路径
            
        Returns:
            操作结果
        """
        if not self._is_safe_path(directory):
            return f"错误: 路径 {directory} 不安全"
        
        try:
            Path(directory).mkdir(parents=True, exist_ok=True)
            return f"目录已创建/确认: {directory}"
        except Exception as e:
            logger.error(f"Create dir error: {e}")
            return f"错误: 创建目录失败 - {e}"


def create_file_io_tool() -> FileIOTool:
    """创建文件工具的便捷函数"""
    return FileIOTool()
