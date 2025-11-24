"""
Market Intelligence MCP Server - Remote HTTP Version
Provides tools for stock prices, market news, historical data, and stock comparison.
Uses Streamable HTTP transport for remote deployment.
"""

import asyncio
import os
import logging
from datetime import datetime
from typing import Optional

import yfinance as yf
import aiohttp
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Initialize MCP server
mcp = FastMCP(
    name="Market Intelligence Tools",
    host="0.0.0.0",
    port=8000
)


@mcp.tool()
async def get_stock_price(symbol: str) -> dict:
    """
    Get current stock price and basic information for a given symbol.
    
    Args:
        symbol: Stock ticker symbol (e.g., 'AAPL', 'GOOGL', 'MSFT')
    
    Returns:
        Dictionary containing current price, previous close, change, volume, 
        market cap, and company name
    """
    try:
        logger.info(f"Fetching stock price for {symbol}")
        ticker = yf.Ticker(symbol.upper())
        info = ticker.info
        
        current_price = info.get("currentPrice") or info.get("regularMarketPrice")
        previous_close = info.get("previousClose")
        
        if current_price is None:
            return {
                "error": f"Unable to fetch price for {symbol}. Symbol may be invalid.",
                "symbol": symbol.upper()
            }
        
        change = 0.0
        change_percent = 0.0
        
        if previous_close and previous_close != 0:
            change = current_price - previous_close
            change_percent = (change / previous_close) * 100
        
        result = {
            "symbol": symbol.upper(),
            "company_name": info.get("longName") or info.get("shortName") or symbol,
            "current_price": round(current_price, 2),
            "previous_close": round(previous_close, 2) if previous_close else "N/A",
            "change": round(change, 2),
            "change_percent": round(change_percent, 2),
            "volume": info.get("volume", "N/A"),
            "market_cap": info.get("marketCap", "N/A"),
            "day_high": info.get("dayHigh", "N/A"),
            "day_low": info.get("dayLow", "N/A"),
            "52_week_high": info.get("fiftyTwoWeekHigh", "N/A"),
            "52_week_low": info.get("fiftyTwoWeekLow", "N/A"),
        }
        
        logger.info(f"Successfully fetched data for {symbol}")
        return result
        
    except Exception as e:
        logger.error(f"Error fetching stock price for {symbol}: {e}")
        return {
            "error": str(e), 
            "symbol": symbol.upper(),
            "message": "Failed to fetch stock data. Please check the symbol."
        }


@mcp.tool()
async def get_market_news(
    query: str = "stock market",
    num_articles: int = 5
) -> list:
    """
    Get latest market news articles from NewsAPI.
    
    Args:
        query: Search query for news articles (default: "stock market")
        num_articles: Number of articles to return (default: 5, max: 10)
    
    Returns:
        List of news articles with title, description, url, published date, 
        and source
    """
    try:
        logger.info(f"Fetching market news for query: {query}")
        
        api_key = os.getenv("NEWS_API_KEY")
        if not api_key:
            return [{
                "error": "NEWS_API_KEY not configured",
                "message": "Please set NEWS_API_KEY in your .env file"
            }]
        
        # Limit num_articles to reasonable range
        num_articles = max(1, min(num_articles, 10))
        
        url = "https://newsapi.org/v2/everything"
        params = {
            "q": query,
            "apiKey": api_key,
            "sortBy": "publishedAt",
            "pageSize": num_articles,
            "language": "en"
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    return [{
                        "error": f"NewsAPI returned status {response.status}",
                        "message": "Failed to fetch news"
                    }]
                
                data = await response.json()
                
                if data.get("status") != "ok":
                    return [{
                        "error": data.get("message", "API error"),
                        "code": data.get("code", "unknown")
                    }]
                
                articles = []
                for article in data.get("articles", [])[:num_articles]:
                    articles.append({
                        "title": article.get("title"),
                        "description": article.get("description"),
                        "url": article.get("url"),
                        "published_at": article.get("publishedAt"),
                        "source": article.get("source", {}).get("name"),
                        "author": article.get("author")
                    })
                
                logger.info(f"Successfully fetched {len(articles)} news articles")
                return articles
                
    except aiohttp.ClientError as e:
        logger.error(f"HTTP error fetching news: {e}")
        return [{"error": str(e), "message": "Network error fetching news"}]
    except Exception as e:
        logger.error(f"Error fetching market news: {e}")
        return [{"error": str(e), "message": "Failed to fetch news"}]


@mcp.tool()
async def get_stock_history(
    symbol: str,
    period: str = "1mo"
) -> dict:
    """
    Get historical stock price data for technical analysis.
    
    Args:
        symbol: Stock ticker symbol (e.g., 'AAPL')
        period: Time period for history. Valid values:
                1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max
                (default: '1mo')
    
    Returns:
        Dictionary with historical data including period high, low, 
        latest close, and average volume
    """
    try:
        logger.info(f"Fetching stock history for {symbol} over {period}")
        
        # Validate period
        valid_periods = ["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", 
                        "5y", "10y", "ytd", "max"]
        if period not in valid_periods:
            return {
                "error": f"Invalid period '{period}'",
                "valid_periods": valid_periods,
                "symbol": symbol.upper()
            }
        
        ticker = yf.Ticker(symbol.upper())
        hist = ticker.history(period=period)
        
        if hist.empty:
            return {
                "error": f"No historical data available for {symbol}",
                "symbol": symbol.upper(),
                "period": period
            }
        
        result = {
            "symbol": symbol.upper(),
            "period": period,
            "data_points": len(hist),
            "start_date": hist.index[0].strftime("%Y-%m-%d"),
            "end_date": hist.index[-1].strftime("%Y-%m-%d"),
            "latest_close": round(float(hist['Close'].iloc[-1]), 2),
            "period_high": round(float(hist['High'].max()), 2),
            "period_low": round(float(hist['Low'].min()), 2),
            "average_volume": int(hist['Volume'].mean()),
            "total_volume": int(hist['Volume'].sum()),
            "price_change": round(
                float(hist['Close'].iloc[-1] - hist['Close'].iloc[0]), 2
            ),
            "price_change_percent": round(
                ((hist['Close'].iloc[-1] - hist['Close'].iloc[0]) / 
                 hist['Close'].iloc[0]) * 100, 2
            )
        }
        
        logger.info(f"Successfully fetched historical data for {symbol}")
        return result
        
    except Exception as e:
        logger.error(f"Error fetching stock history for {symbol}: {e}")
        return {
            "error": str(e),
            "symbol": symbol.upper(),
            "period": period,
            "message": "Failed to fetch historical data"
        }


@mcp.tool()
async def compare_stocks(symbols: list[str]) -> dict:
    """
    Compare multiple stocks side by side with key metrics.
    
    Args:
        symbols: List of stock ticker symbols to compare 
                 (e.g., ['AAPL', 'GOOGL', 'MSFT'])
                 Maximum 5 stocks at a time
    
    Returns:
        Dictionary with comparison data for all provided symbols including
        price, market cap, P/E ratio, dividend yield, and 52-week range
    """
    try:
        logger.info(f"Comparing stocks: {symbols}")
        
        if not symbols or not isinstance(symbols, list):
            return {
                "error": "symbols must be a non-empty list",
                "example": ["AAPL", "GOOGL", "MSFT"]
            }
        
        # Limit to 5 stocks to avoid overwhelming responses
        if len(symbols) > 5:
            return {
                "error": "Maximum 5 stocks can be compared at once",
                "provided": len(symbols),
                "limit": 5
            }
        
        comparisons = {}
        
        for symbol in symbols:
            try:
                ticker = yf.Ticker(symbol.upper())
                info = ticker.info
                
                current_price = info.get("currentPrice") or info.get(
                    "regularMarketPrice"
                )
                
                comparisons[symbol.upper()] = {
                    "company_name": info.get("longName") or info.get(
                        "shortName"
                    ) or symbol,
                    "current_price": round(current_price, 2) if current_price 
                                     else "N/A",
                    "market_cap": info.get("marketCap", "N/A"),
                    "pe_ratio": round(info.get("trailingPE", 0), 2) if info.get(
                        "trailingPE"
                    ) else "N/A",
                    "dividend_yield": round(
                        info.get("dividendYield", 0) * 100, 2
                    ) if info.get("dividendYield") else "N/A",
                    "52_week_high": info.get("fiftyTwoWeekHigh", "N/A"),
                    "52_week_low": info.get("fiftyTwoWeekLow", "N/A"),
                    "beta": round(info.get("beta", 0), 2) if info.get(
                        "beta"
                    ) else "N/A",
                    "volume": info.get("volume", "N/A"),
                    "avg_volume": info.get("averageVolume", "N/A"),
                }
                
            except Exception as e:
                logger.warning(f"Error fetching data for {symbol}: {e}")
                comparisons[symbol.upper()] = {
                    "error": str(e),
                    "message": f"Failed to fetch data for {symbol}"
                }
        
        result = {
            "comparison": comparisons,
            "symbols_analyzed": len(symbols),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        
        logger.info(f"Successfully compared {len(symbols)} stocks")
        return result
        
    except Exception as e:
        logger.error(f"Error comparing stocks: {e}")
        return {
            "error": str(e),
            "message": "Failed to compare stocks"
        }


@mcp.tool()
async def get_market_summary() -> dict:
    """
    Get a summary of major market indices and their current status.
    
    Returns:
        Dictionary with data for major indices: S&P 500, Dow Jones, NASDAQ,
        Russell 2000, including current values and daily changes
    """
    try:
        logger.info("Fetching market summary for major indices")
        
        indices = {
            "^GSPC": "S&P 500",
            "^DJI": "Dow Jones Industrial Average",
            "^IXIC": "NASDAQ Composite",
            "^RUT": "Russell 2000"
        }
        
        summary = {}
        
        for symbol, name in indices.items():
            try:
                ticker = yf.Ticker(symbol)
                info = ticker.info
                hist = ticker.history(period="1d")
                
                if not hist.empty:
                    current = float(hist['Close'].iloc[-1])
                    open_price = float(hist['Open'].iloc[-1])
                    change = current - open_price
                    change_percent = (change / open_price) * 100
                    
                    summary[name] = {
                        "symbol": symbol,
                        "value": round(current, 2),
                        "change": round(change, 2),
                        "change_percent": round(change_percent, 2),
                        "high": round(float(hist['High'].iloc[-1]), 2),
                        "low": round(float(hist['Low'].iloc[-1]), 2),
                    }
                else:
                    summary[name] = {
                        "symbol": symbol,
                        "error": "No data available"
                    }
                    
            except Exception as e:
                logger.warning(f"Error fetching data for {name}: {e}")
                summary[name] = {
                    "symbol": symbol,
                    "error": str(e)
                }
        
        result = {
            "market_summary": summary,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "market_status": "Data fetched successfully"
        }
        
        logger.info("Successfully fetched market summary")
        return result
        
    except Exception as e:
        logger.error(f"Error fetching market summary: {e}")
        return {
            "error": str(e),
            "message": "Failed to fetch market summary"
        }


# Health check endpoint (optional but recommended)
@mcp.custom_route("/health", methods=["GET"])
async def health_check(request):
    """Health check endpoint for monitoring"""
    return JSONResponse({
        "status": "healthy",
        "timestamp": datetime.now().isoformat()
    })


# Run the MCP server
if __name__ == "__main__":
    # Get port from environment (Railway, Render, etc. set PORT automatically)
    port = int(os.getenv("PORT", 8000))
    host = os.getenv("HOST", "0.0.0.0")
    
    logger.info("=" * 60)
    logger.info("Starting Market Intelligence MCP Server (Remote Mode)")
    logger.info("=" * 60)
    logger.info(f"Host: {host}")
    logger.info(f"Port: {port}")
    logger.info(f"Endpoint: http://{host}:{port}/mcp")
    logger.info(f"Health Check: http://{host}:{port}/health")
    logger.info("")
    logger.info("Available tools:")
    logger.info("  - get_stock_price: Get current stock price and info")
    logger.info("  - get_market_news: Fetch latest market news")
    logger.info("  - get_stock_history: Get historical price data")
    logger.info("  - compare_stocks: Compare multiple stocks")
    logger.info("  - get_market_summary: Get major market indices summary")
    logger.info("=" * 60)
    
    # Run with HTTP transport (Streamable HTTP)
    # FastMCP automatically creates the /mcp endpoint
    asyncio.run(mcp.run(transport="streamable-http"))