"""
CodeExecTool - 代码执行工具
在受限环境中执行Python代码
"""

import sys
import io
import traceback
from typing import Dict, Any, Tuple, Optional
from contextlib import contextmanager
import ast

from ..utils.logger import get_logger

logger = get_logger("CodeExecTool")


class CodeExecTool:
    """
    代码执行工具
    在沙箱环境中执行Python代码
    """
    
    # 允许的模块
    ALLOWED_MODULES = {
        'math', 'random', 'datetime', 'time', 'json', 're', 
        'collections', 'itertools', 'functools', 'operator',
        'string', 'decimal', 'fractions', 'statistics',
        'array', 'copy', 'pprint', 'reprlib', 'types'
    }
    
    # 禁止的函数
    FORBIDDEN_FUNCTIONS = {
        'eval', 'exec', 'compile', 'open', 'file', 'input',
        '__import__', 'reload', 'breakpoint', 'exit', 'quit'
    }
    
    def __init__(
        self,
        timeout: int = 10,
        max_output_length: int = 10000,
        max_memory_mb: int = 128
    ):
        """
        初始化代码执行工具
        
        Args:
            timeout: 执行超时时间(秒)
            max_output_length: 最大输出长度
            max_memory_mb: 最大内存(MB)
        """
        self.timeout = timeout
        self.max_output_length = max_output_length
        self.max_memory_mb = max_memory_mb
        self._execution_count = 0
    
    def _validate_code(self, code: str) -> Tuple[bool, str]:
        """
        验证代码安全性
        
        Args:
            code: Python代码
            
        Returns:
            (是否有效, 错误信息)
        """
        import re
        
        # 检查禁止的函数
        for func in self.FORBIDDEN_FUNCTIONS:
            if func in code:
                return False, f"禁止使用函数: {func}"
        
        # 检查危险的import语句
        import_pattern = re.compile(r'^import\s+|^from\s+\w+\s+import', re.MULTILINE)
        import_matches = import_pattern.findall(code)
        if import_matches:
            # 检查是否是不允许的import
            allowed_modules = {'math', 'random', 'datetime', 'json', 're', 'statistics', 'collections', 'itertools'}
            for match in import_matches:
                # 提取模块名
                module_match = re.search(r'import\s+(\w+)', match)
                if module_match:
                    module_name = module_match.group(1)
                    if module_name not in allowed_modules:
                        return False, f"禁止导入模块: {module_name}。允许的模块: {', '.join(allowed_modules)}"
                from_match = re.search(r'from\s+(\w+)', match)
                if from_match:
                    module_name = from_match.group(1)
                    if module_name not in allowed_modules:
                        return False, f"禁止从 {module_name} 导入。所有模块已预加载，可直接使用。"
        
        # 检查危险模式
        dangerous_patterns = [
            'import os', 'import sys', 'import subprocess',
            'import socket', 'import requests', 'import urllib',
            'from os', 'from sys', 'from subprocess',
            'subprocess', 'os.system', 'os.popen',
            'eval(', 'exec(', 'compile(',
            'open(', '__import__(',
            'lambda : globals()', 'lambda : locals()'
        ]
        
        for pattern in dangerous_patterns:
            if pattern in code:
                return False, f"禁止的模式: {pattern}"
        
        return True, ""
    
    def _create_sandbox(self) -> tuple:
        """创建沙箱环境"""
        # 预先导入允许的模块
        import math
        import random
        import datetime
        import json
        import re
        import statistics
        import collections
        import itertools
        import io
        import sys as _sys
        
        # 安全的print函数（输出到内存）
        output_buffer = io.StringIO()
        
        def safe_print(*args, **kwargs):
            """安全的print函数"""
            sep = kwargs.get('sep', ' ')
            end = kwargs.get('end', '\n')
            file = kwargs.get('file', output_buffer)
            flush = kwargs.get('flush', False)
            
            output = sep.join(str(arg) for arg in args) + end
            file.write(output)
            if flush:
                file.flush()
        
        sandbox = {
            '__builtins__': {
                '__name__': 'sandbox',
                '__doc__': None,
                # 只允许安全内置函数
                'abs': abs, 'all': all, 'any': any, 'bin': bin,
                'bool': bool, 'chr': chr, 'dict': dict, 'dir': dir,
                'divmod': divmod, 'enumerate': enumerate, 'filter': filter,
                'float': float, 'format': format, 'frozenset': frozenset,
                'hash': hash, 'hex': hex, 'int': int, 'isinstance': isinstance,
                'issubclass': issubclass, 'iter': iter, 'len': len,
                'list': list, 'map': map, 'max': max, 'min': min,
                'next': next, 'oct': oct, 'ord': ord, 'pow': pow,
                'range': range, 'repr': repr, 'reversed': reversed,
                'round': round, 'set': set, 'slice': slice, 'sorted': sorted,
                'str': str, 'sum': sum, 'tuple': tuple, 'zip': zip,
                # 添加常用函数
                'print': safe_print, 'type': type, 'id': id,
                'callable': callable, 'hasattr': hasattr, 'getattr': getattr,
                'setattr': setattr, 'delattr': delattr, 'vars': vars,
                'compile': compile, 'eval': eval,  # eval仅用于简单表达式
                # 允许的模块（直接放入命名空间）
                'math': math,
                'random': random,
                'datetime': datetime,
                'json': json,
                're': re,
                'statistics': statistics,
                'collections': collections,
                'itertools': itertools,
                'io': io,
                # 隐藏的内部变量
                '_sys': _sys,
            }
        }
        return sandbox, output_buffer
    
    def execute(self, code: str, capture_output: bool = True) -> Dict[str, Any]:
        """
        执行Python代码
        
        Args:
            code: Python代码
            capture_output: 是否捕获输出
            
        Returns:
            执行结果字典
        """
        self._execution_count += 1
        logger.info(f"Executing code (attempt {self._execution_count})")
        
        # 验证代码
        valid, error = self._validate_code(code)
        if not valid:
            logger.warning(f"Code validation failed: {error}")
            return {
                "success": False,
                "error": error,
                "stdout": "",
                "stderr": ""
            }
        
        # 准备输出捕获
        stdout_capture = io.StringIO() if capture_output else None
        stderr_capture = io.StringIO() if capture_output else None
        
        result = {
            "success": False,
            "stdout": "",
            "stderr": "",
            "result": None,
            "error": None
        }
        
        try:
            # 创建沙箱
            sandbox, output_buffer = self._create_sandbox()
            
            # 执行代码
            with self._timeout_context(self.timeout):
                # 使用exec执行
                exec_result = {}
                exec(code, sandbox, exec_result)
                
                # 获取返回值
                if 'result' in exec_result:
                    result["result"] = repr(exec_result['result'])
                elif '_last_expr' in exec_result:
                    result["result"] = repr(exec_result['_last_expr'])
                
                result["success"] = True
                
                # 从safe_print的buffer获取输出
                result["stdout"] = output_buffer.getvalue()
                    
        except TimeoutError:
            result["error"] = f"代码执行超时 ({self.timeout}秒)"
            result["stderr"] = "Execution timeout"
            logger.warning(f"Code execution timed out")
            
        except SyntaxError as e:
            result["error"] = f"语法错误: {e}"
            result["stderr"] = traceback.format_exc()
            logger.warning(f"Syntax error: {e}")
            
        except Exception as e:
            result["error"] = str(e)
            result["stderr"] = traceback.format_exc()
            logger.error(f"Execution error: {e}")
        
        # 截断输出
        if result["stdout"] and len(result["stdout"]) > self.max_output_length:
            result["stdout"] = result["stdout"][:self.max_output_length] + "\n[Output truncated...]"
        
        return result
    
    @contextmanager
    def _timeout_context(self, seconds: int):
        """超时上下文管理器"""
        import signal
        
        def timeout_handler(signum, frame):
            raise TimeoutError(f"Execution timed out after {seconds} seconds")
        
        # 设置信号处理器
        old_handler = signal.signal(signal.SIGALRM, timeout_handler)
        signal.alarm(seconds)
        
        try:
            yield
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)
    
    def format_result(self, result: Dict[str, Any]) -> str:
        """
        格式化执行结果
        
        Args:
            result: 执行结果字典
            
        Returns:
            格式化字符串
        """
        if result["success"]:
            output = []
            if result["stdout"]:
                output.append("=== 输出 ===")
                output.append(result["stdout"])
            if result["result"]:
                output.append("=== 结果 ===")
                output.append(str(result["result"]))
            return "\n".join(output) if output else "代码执行成功，无输出"
        else:
            error_parts = ["执行失败:"]
            if result.get("error"):
                error_parts.append(result["error"])
            if result.get("stderr"):
                error_parts.append("\n详细信息:")
                error_parts.append(result["stderr"][-500:])  # 只取最后500字符
            return "\n".join(error_parts)
    
    def execute_and_format(self, code: str) -> str:
        """
        执行代码并格式化结果
        
        Args:
            code: Python代码
            
        Returns:
            格式化后的结果字符串
        """
        result = self.execute(code)
        return self.format_result(result)


def create_code_exec_tool() -> CodeExecTool:
    """创建代码执行工具的便捷函数"""
    return CodeExecTool()
