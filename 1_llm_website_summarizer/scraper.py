"""
Website Scraper V1 - Enhanced scraper with BeautifulSoup + Playwright fallback
Author: Saquib
"""

from __future__ import annotations  # Enables modern type hints like list[str] in older Python (3.9)

from bs4 import BeautifulSoup
import requests
from urllib.parse import urljoin, urldefrag
from typing import Optional
import logging

# Set up logging for debugging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Standard headers to mimic a real browser
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

# Tags to remove from content (noise reduction)
IRRELEVANT_TAGS = [
    "script", "style", "img", "input", "noscript", 
    "header", "footer", "nav", "aside", "form",
    "button", "iframe", "svg", "canvas"
]

# Minimum content threshold to trigger Playwright fallback
MIN_CONTENT_LENGTH = 500


# =============================================================================
# BeautifulSoup-based scraping (fast, for static sites)
# =============================================================================

def fetch_website_contents(
    url: str, 
    max_chars: int = 5_000, 
    timeout: int = 15,
    use_playwright_fallback: bool = True
) -> str:
    """
    Return the title and visible text of the website at the given URL.
    
    Falls back to Playwright if content is too short (JS-rendered site likely).
    
    Args:
        url: The website URL to scrape
        max_chars: Maximum characters to return (default 5000)
        timeout: Request timeout in seconds
        use_playwright_fallback: Whether to try Playwright if content is sparse
    
    Returns:
        String containing title and text content
    """
    # First try with BeautifulSoup (faster)
    content = _fetch_with_beautifulsoup(url, max_chars, timeout)
    
    # Check if we got an error
    if content.startswith("Error") or content.startswith("Non-HTML"):
        return content
    
    # Check content length - if too short, site might be JS-rendered
    text_only = content.split("\n\n", 1)[1] if "\n\n" in content else content
    
    if use_playwright_fallback and len(text_only.strip()) < MIN_CONTENT_LENGTH:
        logger.info(f"Content too short ({len(text_only)} chars), trying Playwright...")
        playwright_content = _fetch_with_playwright(url, max_chars, timeout)
        
        # Only use Playwright result if it's substantially better
        if playwright_content and len(playwright_content) > len(content) * 1.5:
            logger.info(f"Playwright returned more content ({len(playwright_content)} chars)")
            return playwright_content
        else:
            logger.info("Playwright didn't improve results, using BeautifulSoup content")
    
    return content


def _fetch_with_beautifulsoup(url: str, max_chars: int, timeout: int) -> str:
    """Internal function: Fetch using requests + BeautifulSoup"""
    try:
        response = requests.get(url, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
    except requests.Timeout:
        return f"Error: Request timed out after {timeout} seconds for {url}"
    except requests.ConnectionError:
        return f"Error: Could not connect to {url}"
    except requests.RequestException as e:
        return f"Error fetching {url}: {e}"
    
    # Skip non-HTML responses (PDF, images, etc.)
    content_type = response.headers.get("Content-Type", "")
    if "text/html" not in content_type.lower():
        return f"Non-HTML content at {url} (Content-Type: {content_type})"
    
    soup = BeautifulSoup(response.text, "html.parser")
    
    # Extract title safely
    title = "No title found"
    if soup.title and soup.title.string:
        title = soup.title.get_text(strip=True)
    
    # Extract body text
    text = ""
    if soup.body:
        # Remove irrelevant tags
        for tag_name in IRRELEVANT_TAGS:
            for tag in soup.body.find_all(tag_name):
                tag.decompose()
        
        # Also remove elements with common navigation/ad classes
        for element in soup.body.find_all(class_=lambda x: x and any(
            term in str(x).lower() for term in 
            ["nav", "menu", "sidebar", "footer", "header", "cookie", "banner", "ad-", "advertisement"]
        )):
            element.decompose()
        
        text = soup.body.get_text(separator="\n", strip=True)
        
        # Clean up excessive whitespace
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        text = "\n".join(lines)
    
    return (title + "\n\n" + text)[:max_chars]


# =============================================================================
# Playwright-based scraping (slower, for JS-heavy sites)
# =============================================================================

def _fetch_with_playwright(url: str, max_chars: int, timeout: int) -> Optional[str]:
    """
    Internal function: Fetch using Playwright for JavaScript-rendered pages.
    
    Returns None if Playwright is not installed or fails.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.warning("Playwright not installed. Run: pip install playwright && playwright install")
        return None
    
    try:
        with sync_playwright() as p:
            # Use Chromium in headless mode
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=HEADERS["User-Agent"],
                viewport={"width": 1280, "height": 720}
            )
            page = context.new_page()
            
            # Navigate and wait for network to settle
            page.goto(url, wait_until="networkidle", timeout=timeout * 1000)
            
            # Get title
            title = page.title() or "No title found"
            
            # Remove unwanted elements via JavaScript
            page.evaluate("""
                const selectorsToRemove = [
                    'script', 'style', 'noscript', 'iframe',
                    'header', 'footer', 'nav', 'aside',
                    '[class*="cookie"]', '[class*="banner"]',
                    '[class*="nav"]', '[class*="menu"]',
                    '[class*="sidebar"]', '[class*="ad-"]'
                ];
                selectorsToRemove.forEach(selector => {
                    document.querySelectorAll(selector).forEach(el => el.remove());
                });
            """)
            
            # Get clean text content
            text = page.inner_text("body")
            
            # Clean up whitespace
            lines = [line.strip() for line in text.split("\n") if line.strip()]
            text = "\n".join(lines)
            
            browser.close()
            
            return (title + "\n\n" + text)[:max_chars]
            
    except Exception as e:
        logger.error(f"Playwright error: {e}")
        return None


# =============================================================================
# Link extraction
# =============================================================================

def fetch_website_links(url: str, timeout: int = 15) -> list[str]:
    """
    Return normalized, absolute links on the website at the given URL.
    
    Filters out:
    - mailto:, tel:, javascript: links
    - Fragment-only links (#section)
    - Duplicate links
    
    Args:
        url: The website URL to scrape
        timeout: Request timeout in seconds
    
    Returns:
        List of unique, absolute URLs found on the page
    """
    try:
        response = requests.get(url, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Error fetching links from {url}: {e}")
        return []
    
    soup = BeautifulSoup(response.text, "html.parser")
    
    links: list[str] = []
    for a_tag in soup.find_all("a"):
        href = a_tag.get("href")
        if not href:
            continue
        
        # Skip junk schemes
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        
        # Make absolute and remove fragments
        absolute_url = urljoin(url, href)
        absolute_url, _ = urldefrag(absolute_url)
        
        links.append(absolute_url)
    
    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_links: list[str] = []
    for link in links:
        if link not in seen:
            seen.add(link)
            unique_links.append(link)
    
    return unique_links


# =============================================================================
# Quick test
# =============================================================================

if __name__ == "__main__":
    # Test the scraper
    test_url = "https://www.anthropic.com"
    print(f"Testing scraper on: {test_url}\n")
    print("=" * 50)
    
    content = fetch_website_contents(test_url)
    print(f"Content length: {len(content)} characters")
    print("-" * 50)
    print(content[:1000] + "..." if len(content) > 1000 else content)