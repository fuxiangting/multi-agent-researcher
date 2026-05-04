"""
WebReaderTool - 网页读取工具
获取网页文本内容，提取关键信息
"""

import requests
from typing import Dict, List, Optional, Any
from bs4 import BeautifulSoup
import re
from urllib.parse import urlparse

from ..utils.logger import get_logger

logger = get_logger("WebReaderTool")


class WebReaderTool:
    """
    网页读取工具
    支持获取网页文本、提取关键信息
    """
    
    def __init__(
        self,
        timeout: int = 30,
        max_content_length: int = 50000
    ):
        """
        初始化网页读取工具
        
        Args:
            timeout: 请求超时时间(秒)
            max_content_length: 最大内容长度
        """
        self.timeout = timeout
        self.max_content_length = max_content_length
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        }
    
    def read(self, url: str) -> str:
        """
        读取网页内容
        
        Args:
            url: 网页URL
            
        Returns:
            网页文本内容
        """
        logger.info(f"Reading webpage: {url}")
        
        try:
            response = requests.get(url, headers=self.headers, timeout=self.timeout)
            response.raise_for_status()
            
            # 检测编码
            encoding = response.apparent_encoding or 'utf-8'
            if encoding.lower() in ['gb2312', 'gbk']:
                encoding = 'gbk'
            
            html = response.content.decode(encoding, errors='replace')
            text = self._extract_text(html)
            
            # 截断过长的内容
            if len(text) > self.max_content_length:
                text = text[:self.max_content_length] + "\n\n[内容已截断...]"
            
            logger.info(f"Extracted {len(text)} characters from {url}")
            return text
            
        except requests.exceptions.Timeout:
            logger.error(f"Timeout reading {url}")
            return f"错误: 读取 {url} 超时"
        except requests.exceptions.RequestException as e:
            logger.error(f"Request error: {e}")
            return f"错误: 无法读取 {url} - {e}"
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            return f"错误: {e}"
    
    def _extract_text(self, html: str) -> str:
        """
        从HTML中提取文本
        
        Args:
            html: HTML内容
            
        Returns:
            纯文本内容
        """
        soup = BeautifulSoup(html, 'lxml')
        
        # 移除脚本和样式
        for tag in soup(['script', 'style', 'nav', 'footer', 'header', 'aside']):
            tag.decompose()
        
        # 获取正文
        text = soup.get_text(separator='\n', strip=True)
        
        # 清理空白
        lines = [line.strip() for line in text.split('\n')]
        lines = [line for line in lines if line]
        text = '\n'.join(lines)
        
        return text
    
    def extract_info(self, url: str, keywords: List[str] = None) -> Dict[str, Any]:
        """
        提取网页关键信息
        
        Args:
            url: 网页URL
            keywords: 关键词列表，用于匹配
            
        Returns:
            提取的信息字典
        """
        text = self.read(url)
        
        if text.startswith("错误"):
            return {"error": text, "url": url}
        
        # 提取标题
        try:
            response = requests.get(url, headers=self.headers, timeout=self.timeout)
            soup = BeautifulSoup(response.content, 'lxml')
            title = soup.title.string if soup.title else ""
        except:
            title = ""
        
        # 简单关键词匹配
        matched_content = []
        if keywords:
            text_lower = text.lower()
            for keyword in keywords:
                if keyword.lower() in text_lower:
                    # 找到关键词所在段落
                    lines = text.split('\n')
                    for line in lines:
                        if keyword.lower() in line.lower():
                            matched_content.append(line.strip())
                            break
        
        return {
            "url": url,
            "title": title,
            "content": text[:5000],  # 限制内容长度
            "matched_content": matched_content[:10],  # 最多10条匹配
            "length": len(text)
        }
    
    def extract_structured_data(self, url: str) -> Dict[str, Any]:
        """
        提取结构化数据（如果页面有JSON-LD等）
        
        Args:
            url: 网页URL
            
        Returns:
            结构化数据
        """
        try:
            response = requests.get(url, headers=self.headers, timeout=self.timeout)
            soup = BeautifulSoup(response.content, 'lxml')
            
            # 查找JSON-LD
            json_ld = soup.find('script', type='application/ld+json')
            if json_ld:
                import json
                try:
                    return json.loads(json_ld.string)
                except:
                    pass
            
            # 查找meta标签
            meta_data = {}
            for meta in soup.find_all('meta'):
                name = meta.get('name') or meta.get('property', '')
                content = meta.get('content', '')
                if name and content:
                    meta_data[name] = content
            
            return {"meta": meta_data}
            
        except Exception as e:
            logger.error(f"Error extracting structured data: {e}")
            return {"error": str(e)}
    
    def is_valid_url(self, url: str) -> bool:
        """
        检查URL是否有效
        
        Args:
            url: URL字符串
            
        Returns:
            是否有效
        """
        try:
            result = urlparse(url)
            return all([result.scheme in ['http', 'https'], result.netloc])
        except:
            return False
    
    def batch_read(self, urls: List[str], max_urls: int = 5) -> Dict[str, str]:
        """
        批量读取多个URL
        
        Args:
            urls: URL列表
            max_urls: 最大读取数量
            
        Returns:
            {url: content} 字典
        """
        results = {}
        urls = urls[:max_urls]  # 限制数量
        
        for url in urls:
            if self.is_valid_url(url):
                results[url] = self.read(url)
        
        return results
    
    def summarize(self, url: str, max_length: int = 1000) -> str:
        """
        读取并摘要网页内容
        
        Args:
            url: 网页URL
            max_length: 最大摘要长度
            
        Returns:
            摘要文本
        """
        text = self.read(url)
        
        if text.startswith("错误"):
            return text
        
        # 简单摘要：取前N个字符
        if len(text) > max_length:
            return text[:max_length] + "..."
        
        return text


def create_web_reader_tool() -> WebReaderTool:
    """创建网页读取工具的便捷函数"""
    return WebReaderTool()
