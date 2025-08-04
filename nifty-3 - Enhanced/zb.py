import requests
import pandas as pd
import time
from datetime import datetime, timedelta
from dash import Dash, dcc, html, Input, Output
import plotly.graph_objs as go
import dash_bootstrap_components as dbc
from requests.exceptions import RequestException
import random
import logging
from functools import wraps
import json
from typing import Optional, Dict, Any
import threading
from urllib.parse import urljoin

# Enhanced logging setup
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('nse_scraper.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Thread-safe session management
session_lock = threading.Lock()

# Enhanced configuration
SCRAPER_CONFIG = {
    'max_concurrent_requests': 3,
    'session_refresh_interval': 3600,  # 1 hour
    'health_check_interval': 300,      # 5 minutes
    'circuit_breaker_threshold': 5,
    'rate_limit_delay': (1, 3),
    'user_agents': [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ]
}

# Circuit breaker pattern
class CircuitBreaker:
    def __init__(self, failure_threshold=5, timeout=60):
        self.failure_threshold = failure_threshold
        self.timeout = timeout
        self.failure_count = 0
        self.last_failure_time = None
        self.state = 'closed'  # closed, open, half-open
        
    def call(self, func, *args, **kwargs):
        if self.state == 'open':
            if time.time() - self.last_failure_time > self.timeout:
                self.state = 'half-open'
            else:
                raise Exception("Circuit breaker is open")
        
        try:
            result = func(*args, **kwargs)
            if self.state == 'half-open':
                self.state = 'closed'
                self.failure_count = 0
            return result
        except Exception as e:
            self.failure_count += 1
            self.last_failure_time = time.time()
            if self.failure_count >= self.failure_threshold:
                self.state = 'open'
            raise e

circuit_breaker = CircuitBreaker()

# Session health monitoring
class SessionHealthMonitor:
    def __init__(self):
        self.last_successful_request = time.time()
        self.consecutive_failures = 0
        self.total_requests = 0
        self.successful_requests = 0
        
    def record_success(self):
        self.last_successful_request = time.time()
        self.consecutive_failures = 0
        self.successful_requests += 1
        self.total_requests += 1
        
    def record_failure(self):
        self.consecutive_failures += 1
        self.total_requests += 1
        
    def is_healthy(self):
        return (self.consecutive_failures < 3 and 
                time.time() - self.last_successful_request < 600)  # 10 minutes
    
    def get_success_rate(self):
        return self.successful_requests / max(self.total_requests, 1)

health_monitor = SessionHealthMonitor()

# Enhanced user agent rotation
def rotate_user_agent():
    """Rotate user agent to avoid detection"""
    new_ua = random.choice(SCRAPER_CONFIG['user_agents'])
    session.headers.update({"User-Agent": new_ua})
    logger.debug(f"Rotated to user agent: {new_ua[:50]}...")

# Enhanced cookie validation
def validate_session_cookies():
    """Validate that required cookies are present and valid"""
    cookies = session.cookies.get_dict()
    required_cookies = ["_abck", "bm_sv"]
    
    for cookie in required_cookies:
        if cookie not in cookies:
            logger.warning(f"Missing required cookie: {cookie}")
            return False
        if not cookies[cookie]:  # Empty cookie value
            logger.warning(f"Empty cookie value for: {cookie}")
            return False
    
    logger.debug("Session cookies validated successfully")
    return True

# Response validation
def validate_response_data(data: Dict[Any, Any]) -> bool:
    """Validate that response contains expected option chain structure"""
    if not isinstance(data, dict):
        return False
    
    # Check for common NSE option chain fields
    required_fields = ["records", "filtered"]
    if not all(field in data for field in required_fields):
        logger.warning(f"Response missing required fields: {required_fields}")
        return False
        
    if "data" in data["records"] and isinstance(data["records"]["data"], list):
        logger.debug("Response data structure validated")
        return True
        
    logger.warning("Response data structure validation failed")
    return False

# ORIGINAL CODE WITH ENHANCEMENTS INTEGRATED
session = requests.Session()
# Browser-like headers
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/option-chain",
    "Origin": "https://www.nseindia.com",
    "X-Requested-With": "XMLHttpRequest",
    "Connection": "keep-alive",
    "Host": "www.nseindia.com",
}
session.headers.update(headers)

def setup_nse_session(max_attempts=3):
    """
    Establishes NSE session by hitting homepage and collecting cookies.
    Enhanced with robustness features while preserving original functionality.
    """
    base_url = "https://www.nseindia.com"
    
    # Enhanced pre-setup
    with session_lock:
        rotate_user_agent() 
        session.cookies.clear()
        
        for attempt in range(1, max_attempts + 1):
            try:
                print(f"[{datetime.now()}] [Setup] Attempt {attempt} to initialize session...")
                logger.info(f"Session setup attempt {attempt}")
                
                # Original logic with enhanced timeout
                resp = session.get(base_url, timeout=15)
                if resp.status_code == 200:
                    cookie_snapshot = session.cookies.get_dict()
                    if "_abck" in cookie_snapshot and "bm_sv" in cookie_snapshot:
                        print(f"[{datetime.now()}] [Setup] Session cookies set correctly.")
                        
                        # Enhanced validation
                        if validate_session_cookies():
                            health_monitor.record_success()
                            logger.info("Session cookies established and validated successfully")
                            time.sleep(random.uniform(3, 6))  # Simulate browser pause
                            return True
                        else:
                            logger.warning("Cookie validation failed")
                    else:
                        print(f"[{datetime.now()}] [Setup] Cookies missing, got: {cookie_snapshot}")
                        logger.warning(f"Required cookies missing: {cookie_snapshot}")
                else:
                    print(f"[{datetime.now()}] [Setup] Unexpected status code: {resp.status_code}")
                    logger.warning(f"Setup failed with status: {resp.status_code}")
                    
                    # Enhanced error handling
                    if resp.status_code == 403:
                        logger.error("Access forbidden - possible IP blocking")
                        time.sleep(random.uniform(30, 60))
                    elif resp.status_code >= 500:
                        logger.error("Server error - NSE might be down")
                        
            except RequestException as e:
                print(f"[{datetime.now()}] [Setup] Network error: {e}")
                logger.error(f"Network error during setup: {e}")
                health_monitor.record_failure()
                
            except Exception as e:
                logger.error(f"Unexpected error during setup: {e}")
                health_monitor.record_failure()
                
            time.sleep(random.uniform(2.5, 4.5))
            
        logger.error("Failed to establish NSE session after all attempts")
        raise RuntimeError("Failed to establish valid NSE session after multiple attempts.")

def fetch_option_chain_data(api_url, retries=5, delay=3):
    """
    Fetches NSE option chain data with retry, backoff, and auto-session-refresh.
    Enhanced with robustness features while preserving original functionality.
    """
    # Enhanced pre-fetch checks
    time.sleep(random.uniform(*SCRAPER_CONFIG['rate_limit_delay']))
    
    # Health check before making request
    if not health_monitor.is_healthy():
        logger.warning("Session health check failed, refreshing session")
        try:
            setup_nse_session()
        except Exception as e:
            logger.error(f"Failed to refresh unhealthy session: {e}")
    
    # URL validation
    if not api_url.startswith('https://'):
        api_url = urljoin('https://www.nseindia.com/', api_url)
    
    for attempt in range(1, retries + 1):
        try:
            print(f"[{datetime.now()}] [Fetch] Attempt {attempt}...")
            logger.info(f"Fetching data attempt {attempt} from {api_url}")
            
            # Original logic with enhanced timeout and circuit breaker protection
            try:
                response = circuit_breaker.call(session.get, api_url, timeout=15)
            except Exception as cb_error:
                if "Circuit breaker is open" in str(cb_error):
                    logger.warning("Circuit breaker is open, waiting before retry")
                    time.sleep(random.uniform(delay * 3, delay * 5))
                    continue
                raise
                
            timestamp = datetime.now()
            if response.status_code == 200:
                try:
                    data = response.json()
                    
                    # Enhanced validation
                    if validate_response_data(data):
                        print(f"[{timestamp}] [Fetch] Success.")
                        logger.info("Data fetched and validated successfully")
                        health_monitor.record_success()
                        return data
                    else:
                        logger.warning("Response data validation failed")
                        print(f"[{timestamp}] [Fetch] Data validation failed")
                        
                except ValueError as json_error:
                    print(f"[{timestamp}] [Fetch] JSON error: {json_error}")
                    logger.error(f"JSON parsing error: {json_error}")
                    print(f"[{timestamp}] [Fetch] Response snippet: {response.text[:250]}")
                    
            elif response.status_code in [401, 403]:
                print(f"[{timestamp}] [Fetch] Access denied ({response.status_code}). Refreshing session...")
                logger.warning(f"Access denied {response.status_code}, refreshing session")
                health_monitor.record_failure()
                setup_nse_session()
                
            elif response.status_code == 429:
                wait_time = random.uniform(delay * 2, delay * 3)
                print(f"[{timestamp}] [Fetch] Rate limit. Waiting {wait_time:.2f}s...")
                logger.warning(f"Rate limited, waiting {wait_time:.2f}s")
                time.sleep(wait_time)
                
            elif response.status_code >= 500:
                logger.error(f"Server error {response.status_code} - NSE might be experiencing issues")
                wait_time = random.uniform(delay * 3, delay * 5)
                time.sleep(wait_time)
                
            else:
                print(f"[{timestamp}] [Fetch] Unexpected HTTP {response.status_code}")
                logger.warning(f"Unexpected HTTP status: {response.status_code}")
                
        except RequestException as e:
            print(f"[{datetime.now()}] [Fetch] Network issue: {e}")
            logger.error(f"Network error: {e}")
            health_monitor.record_failure()
            
        except Exception as e:
            logger.error(f"Unexpected error during fetch: {e}")
            health_monitor.record_failure()
            
        time.sleep(random.uniform(delay, delay + 2))
        
    print(f"[{datetime.now()}] [Fetch] Failed after {retries} attempts.")
    logger.error(f"Failed to fetch data after {retries} attempts")
    health_monitor.record_failure()
    return None

# Initialize session first (once) - enhanced
try:
    setup_nse_session()
    logger.info("Enhanced NSE session initialized successfully")
except Exception as e:
    logger.error(f"Failed to initialize NSE session: {e}")
    raise

# Additional utility functions for monitoring and management
def get_session_stats():
    """Get current session statistics"""
    return {
        'success_rate': health_monitor.get_success_rate(),
        'total_requests': health_monitor.total_requests,
        'consecutive_failures': health_monitor.consecutive_failures,
        'last_successful_request': health_monitor.last_successful_request,
        'circuit_breaker_state': circuit_breaker.state,
        'session_cookies': len(session.cookies),
        'current_user_agent': session.headers.get('User-Agent', '')[:50] + '...'
    }

def reset_session():
    """Force reset session and clear all state"""
    global circuit_breaker, health_monitor
    
    logger.info("Forcing session reset")
    session.cookies.clear()
    circuit_breaker = CircuitBreaker()
    health_monitor = SessionHealthMonitor()
    setup_nse_session()

def safe_fetch_with_fallback(primary_url, fallback_urls=None, **kwargs):
    """Fetch data with fallback URLs in case primary fails"""
    urls_to_try = [primary_url] + (fallback_urls or [])
    
    for i, url in enumerate(urls_to_try):
        try:
            logger.info(f"Trying URL {i+1}/{len(urls_to_try)}: {url}")
            data = fetch_option_chain_data(url, **kwargs)
            if data:
                return data
        except Exception as e:
            logger.warning(f"Failed to fetch from {url}: {e}")
            if i < len(urls_to_try) - 1:
                time.sleep(random.uniform(2, 5))
    
    logger.error("All URLs failed")
    return None

# Health check daemon
def start_health_daemon():
    """Start background health monitoring daemon"""
    def health_check_loop():
        while True:
            try:
                if not health_monitor.is_healthy():
                    logger.info("Health daemon detected unhealthy session, refreshing...")
                    setup_nse_session()
                time.sleep(SCRAPER_CONFIG['health_check_interval'])
            except Exception as e:
                logger.error(f"Health daemon error: {e}")
                time.sleep(60)
    
    health_thread = threading.Thread(target=health_check_loop, daemon=True)
    health_thread.start()
    logger.info("Health monitoring daemon started")

def ensure_session_ready():
    """Ensure session is ready for requests"""
    if not health_monitor.is_healthy():
        logger.info("Session not ready, initializing...")
        setup_nse_session()
    
    if not validate_session_cookies():
        logger.info("Invalid cookies detected, refreshing session...")
        setup_nse_session()

# Auto-start health monitoring
try:
    start_health_daemon()
    logger.info(f"Enhanced session stats: {get_session_stats()}")
except Exception as e:
    logger.error(f"Failed to start health monitoring: {e}")

# Backward compatibility verification
logger.info("Enhanced NSE scraper loaded - all original function names preserved")
logger.info("Available functions: setup_nse_session(), fetch_option_chain_data()")
logger.info("Enhanced utilities: get_session_stats(), reset_session(), safe_fetch_with_fallback()")



# Function to process the option chain data and convert it to a DataFrame
def process_option_chain_data(data):
    if 'filtered' in data and 'data' in data['filtered']:
        option_data = data['filtered']['data']
        rows = []
        for item in option_data:
            for ce_pe in ['CE', 'PE']:
                if ce_pe in item:
                    option = item[ce_pe]
                    rows.append({
                        'strikePrice': option['strikePrice'],
                        'instrumentType': ce_pe,
                        'totalSellQuantity': option['totalSellQuantity'],
                        'changeInOpenInterest': option['changeinOpenInterest']  # Fetching changeInOpenInterest
                    })
        df = pd.DataFrame(rows)
        return df
    else:
        print("Filtered data structure not as expected.")
        return pd.DataFrame()


# Function to extract the top 3 Calls and Puts by totalSellQuantity and display totalSellQuantity
def calculate_top_3_sell_quantity(df):
    top_calls = df[df['instrumentType'] == 'CE'].sort_values(by='totalSellQuantity', ascending=False).head(3)
    top_puts = df[df['instrumentType'] == 'PE'].sort_values(by='totalSellQuantity', ascending=False).head(3)
    total_calls_sell_quantity = top_calls['totalSellQuantity'].sum()
    total_puts_sell_quantity = top_puts['totalSellQuantity'].sum()
    return total_calls_sell_quantity, total_puts_sell_quantity, top_calls, top_puts


# New functionality to save and load historical data
def save_historical_data(calls_data, puts_data):
    """Save historical candle data to CSV."""
    calls_df = pd.DataFrame(calls_data)
    puts_df = pd.DataFrame(puts_data)
    calls_df.to_csv('historical_calls_data.csv', index=False)
    puts_df.to_csv('historical_puts_data.csv', index=False)

def load_historical_data():
    """Load historical candle data from CSV."""
    try:
        calls_df = pd.read_csv('historical_calls_data.csv')
        puts_df = pd.read_csv('historical_puts_data.csv')
        return calls_df.to_dict('records'), puts_df.to_dict('records')
    except FileNotFoundError:
        print("No historical data found. Starting with empty data.")
        return [], []

# Create Dash app with Bootstrap theme
app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP])

# Initialize lists to store historical data
candle_data_calls, candle_data_puts = load_historical_data()

# Track the start of the current candle for calls and puts
current_candle_start_time = None
current_candle_open_calls = None
current_candle_high_calls = None
current_candle_low_calls = None
current_candle_open_puts = None
current_candle_high_puts = None
current_candle_low_puts = None

# Layout of the app
app.layout = dbc.Container([
    dbc.Row([
        dbc.Col(html.H4('Total_sellquantity of Top(bytotalsell)'),
                width={'size': 6, 'offset': 3},
                className='text-center mt-4 mb-4')
    ]),
    # Row for the main plot with fullscreen toggle
    dbc.Row([
        dbc.Col([
            html.Button("⬚", id="main-fullscreen-btn", n_clicks=0, style={'position': 'absolute', 'z-index': '10'}),
            # Add Dropdown for Timeframe Selection
            dbc.Row([
                dbc.Col([
                html.Label('Timeframe:', style={'color': 'white'}),
                    dcc.RadioItems(
                        id='timeframe2-dropdown',
                        options=[
                            {'label': '30s', 'value': 0.5},
                            {'label': '1m', 'value': 1},
                            {'label': '3m', 'value': 3},
                            {'label': '5m', 'value': 5},
                            {'label': '15m', 'value': 15},
                            {'label': '30m', 'value': 30},
                            {'label': '1H', 'value': 60},
                            {'label': '2H', 'value': 120},
                            {'label': '4H', 'value': 240},
                            {'label': '1D', 'value': 1440},  # 1 day = 1440 minutes
                            {'label': '1W', 'value': 10080},  # 1 week = 10080 minutes
                            {'label': '1M', 'value': 43200}  # 1 month = 43200 minutes (approx. 30 days)

                        ],
                        value=1,  # Default value
                        inline=True,  # Stack horizontally
                        style={
                            'backgroundColor': '#333',
                            'color': 'black',
                            'display': 'flex',
                            'align-items': 'center',  # Center align items
                            'justifyContent': 'space-between',  # Space between the items
                            # 'position': 'absolute',
                            # 'top': '15px',  # Adjust as necessary for spacing
                            # 'left': '28px', 
                            # 'zIndex': 10,
                            # 'flexDirection': 'column',
                            # 'alignItems': 'flex-start'  # Aligns items to the right
                        

                            },
                        labelStyle={'marginRight': '15px'}  # Space between labels
                    ),
                ], width=1, id='timeframe2-container',style={'position': 'absolute','top': '20px','left': '28px','zIndex': 10,'flexDirection': 'column','alignItems': 'flex-start'}),
            ], className='mb-4'),

            # Div for button alignment
            html.Div(
                [
                    html.Button("☰", id="main-legend-btn", n_clicks=0),
                ],
                style={
                    'display': 'flex',
                    'width':'4px',
                    'height':'4px',
                    'flexDirection': 'column',
                    'alignItems': 'flex-end',  # Aligns items to the right
                    'position': 'absolute',
                    'right': '15px',  # Adjust as necessary for spacing
                    'top': '28px',  # Adjust vertical position
                    'zIndex': 10,
                }
            ),

            dcc.Graph(
                id='live-update-graph',
                style={'height': '75vh', 'width': '100%', 'padding-right': '0px'},
                config={
                    'displayModeBar': True,  # Show Plotly mode bar
                    'scrollZoom': True,      # Enable zooming with mouse wheel
                    'displaylogo': False    # Hide Plotly logo
                },
                
            )
        ], width=12,style={'position': 'relative'})  # Ensures the mainplot container is relative)
    ], className='custom-plotly-graph', id='main-container'),

    # Row for the subplot with fullscreen toggle
    dbc.Row([
        dbc.Col([
            html.Button("⬚", id="subplot-fullscreen-btn", n_clicks=0, style={'position': 'absolute', 'z-index': '10'}),
            # Div for button alignment
            html.Div(
                [
                    html.Button("☰", id="subplot-legend-btn", n_clicks=0),
                ],
                style={
                    'display': 'flex',
                    'width':'4px',
                    'height':'4px',
                    'flexDirection': 'column',
                    'alignItems': 'flex-end',  # Aligns items to the right
                    'position': 'absolute',
                    'right': '15px',  # Adjust as necessary for spacing
                    'top': '28px',  # Adjust vertical position
                    'zIndex': 11,
                }
            ),
            dcc.Graph(
                id='subplot-graph',
                style={'height': '40vh', 'width': '100%', 'padding-right': '0px'},
                config={
                    'displayModeBar': True,
                    'scrollZoom': True,
                    'displaylogo': False
                },
                
            )
        ], width=12,style={'position': 'relative'})  # Ensures the subplot container is relative)
    ], className='mb-4', id='subplot-container'),

    dbc.Row([
        dbc.Col(dcc.Checklist(
            id='toggle-options',
            options=[
                {'label': 'Show UI Elements', 'value': 'show'}
            ],
            value=['show'],
            inline=True,
            style={'color': 'white'}
        ), width=12)
    ], className='mb-4'),
    dbc.Row([
        dbc.Col([
            html.Label('Select Candlestick Timeframe (seconds)/this_will_be_timeframe_for_saving_into_historical_data:', style={'color': 'white'}),
            dcc.Input(id='timeframe-input', type='number', value=25, min=20, step=5, 
                      style={'marginBottom': '10px', 'width': '100%', 'background-color': '#333', 'color': 'white'}),
        ], width=6, id='timeframe-container'),
        # RSI/MACD Selection
        dbc.Col([
            dbc.Col([
                html.Label('Select Indicator for Subplot:', style={'color': 'black'}),
                dcc.Dropdown(
                    id='indicator-dropdown',
                    options=[
                        {'label': 'RSI', 'value': 'RSI'},
                        {'label': 'MACD', 'value': 'MACD'},
                        {'label': 'Stochastic Oscillator', 'value': 'Stochastic'},
                        {'label': 'Bollinger Bands', 'value': 'Bollinger Bands'}

                    ],
                    value='RSI',
                    style={'backgroundColor': '#333', 'color': 'black'}
                ),
            ], width=6),
        ], className='mb-4'),
    ], className='mb-4'),


    # Inputs for EMAs for Calls
    dbc.Row([
        dbc.Col([
            html.Label('Select EMA Window Size 1 (Calls):', style={'background-color': '#bce0cb','color': 'white'}),
            dcc.Slider(id='ema-slider-calls1', min=5, max=50, step=1, value=10, marks={i: str(i) for i in range(5, 51, 5)}, tooltip={"placement": "bottom", "always_visible": True}),
        ], width=3, id='ema-calls1-container'),

        dbc.Col([
            html.Label('Select EMA Window Size 2 (Calls):', style={'background-color': '#bce0cb','color': 'white'}),
            dcc.Slider(id='ema-slider-calls2', min=5, max=50, step=1, value=20, marks={i: str(i) for i in range(5, 51, 5)}, tooltip={"placement": "bottom", "always_visible": True}),
        ], width=3, id='ema-calls2-container')
    ], className='mb-4'),

    # Inputs for EMAs for Puts
    dbc.Row([
        dbc.Col([
            html.Label('Select EMA Window Size 1 (Puts):', style={'background-color': '#bce0cb','color': 'white'}),
            dcc.Slider(id='ema-slider-puts1', min=5, max=50, step=1, value=15, marks={i: str(i) for i in range(5, 51, 5)}, tooltip={"placement": "bottom", "always_visible": True}),
        ], width=3, id='ema-puts1-container'),

        dbc.Col([
            html.Label('Select EMA Window Size 2 (Puts):', style={'background-color': '#bce0cb','color': 'white'}),
            dcc.Slider(id='ema-slider-puts2', min=5, max=50, step=1, value=25, marks={i: str(i) for i in range(5, 51, 5)}, tooltip={"placement": "bottom", "always_visible": True}),
        ], width=3, id='ema-puts2-container')
    ], className='mb-4'),

    # Toggle to add/remove rangebreaks
    dcc.Checklist(
        id='toggle-rangebreak',
        options=[{'label': 'Remove Rangebreaks', 'value': 'remove'}],
        value=[]
    ),

    # html.Div([
    # # Toggle for theme (light or dark)
	   #  dbc.Switch(
	   #      id='theme-toggle',
	   #      label="Light Mode",  # Label for the toggle switch
	   #      value=False,  # Default value is False (Dark mode)
	   #      style={"margin-bottom": "20px"}
	   #  )
    # ]),
     

    dcc.Interval(
        id='interval-component',
        interval=12 * 1000,  # Interval between data fetches (30 seconds)
        n_intervals=0
    )
], fluid=True, style={'backgroundColor': '#1f1f1f', 'padding': 0, 'margin': 0, 'height': '100vh'})

# Calculate EMA
def calculate_ema(data, window_size):
    return data.ewm(span=window_size, adjust=False).mean()



def calculate_rsi(data, window_size):
    delta = data.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=window_size).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=window_size).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def calculate_macd(data, fast_period=12, slow_period=26, signal_period=9):
    ema_fast = data.ewm(span=fast_period, adjust=False).mean()
    ema_slow = data.ewm(span=slow_period, adjust=False).mean()
    macd = ema_fast - ema_slow
    signal = macd.ewm(span=signal_period, adjust=False).mean()
    hist = macd - signal
    return macd, signal, hist


def calculate_stochastic(data, period=14, smooth_k=3, smooth_d=3):
    lowest_low = data['low'].rolling(window=period).min()
    highest_high = data['high'].rolling(window=period).max()
    
    # %K line
    percent_k = 100 * (data['close'] - lowest_low) / (highest_high - lowest_low)
    
    # Smoothed %K
    smoothed_k = percent_k.rolling(window=smooth_k).mean()
    
    # %D line (smoothed %K)
    percent_d = smoothed_k.rolling(window=smooth_d).mean()
    
    return smoothed_k, percent_d


def calculate_bollinger_enhancements(data, window_size=20, num_std_dev=2):
    sma = data.rolling(window=window_size).mean()
    std_dev = data.rolling(window=window_size).std()
    
    upper_band = sma + (num_std_dev * std_dev)
    lower_band = sma - (num_std_dev * std_dev)

    # Bollinger Bandwidth
    bandwidth = (upper_band - lower_band) / sma
    
    # Bollinger %B
    bollinger_percent_b = (data - lower_band) / (upper_band - lower_band)
    
    return sma, upper_band, lower_band, bandwidth, bollinger_percent_b




def resample_candle_data(candle_data, new_timeframe):
    # Convert 'time' to datetime
    df = pd.DataFrame(candle_data)
    df['time'] = pd.to_datetime(df['time'])

    # Set 'time' as the index
    df.set_index('time', inplace=True)

    # Filter data to only include stock market trading hours (9:15 AM to 3:30 PM)
    df = df.between_time('09:15', '15:30')

    # Determine the appropriate time unit for resampling
    if new_timeframe == 1440:  # Daily candles
        time_unit = 'B'  # Custom business day
    elif new_timeframe == 0.5:  # 30 seconds, half minute
        time_unit = '30S'  # Resample with 30-second intervals
    elif new_timeframe == 10080:  # Weekly
        time_unit = 'W'  # Weekly resampling (Monday-Sunday)
    elif new_timeframe == 43200:  # Monthly
        time_unit = 'M'  # Monthly resampling
    elif new_timeframe >= 60:  # For hourly intervals
        time_unit = f'{new_timeframe // 60}H'  # Convert minutes to hours
    else:
        time_unit = f'{new_timeframe}T'  # Keep using minutes for shorter intervals

    # Resample the data according to the calculated time unit
    resampled_df = df.resample(time_unit).agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last'
    }).dropna()

    # Forward fill missing data points
    resampled_df.fillna(method='ffill', inplace=True)

    # Reset index to return to original format
    resampled_df.reset_index(inplace=True)

    # Special handling for daily candles to ensure they reflect trading hours only
    if new_timeframe == 1440:  # For daily candles
        resampled_df['time'] = resampled_df['time'].dt.date
        resampled_df = resampled_df.groupby('time').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last'
        }).dropna().reset_index()

    return resampled_df.to_dict('records')




# Define colors for calls and puts EMAs
color_ema1_calls = '#eaba9d'  # Color for EMA1 Calls
color_ema2_calls = '#ff6203'  # Color for EMA2 Calls
color_ema1_puts = '#b9a6fc'   # Color for EMA1 Puts
color_ema2_puts = '#6d04cd'   # Color for EMA2 Puts

# Define colors for RSI and levels
color_rsi_calls = '#e29214'     # Color for RSI Calls
color_rsi_puts = '#0257df'      # Color for RSI Puts
color_overbought = '#f2fd1b'    # Color for Overbought Level (70)
color_oversold = '#05ffa4'      # Color for Oversold Level (30)

color_torquoise='#26A69A'
color_faschuia='#ed00ed'
color_macd_zero_line='#beff00'  #color for macd zero line




# Define color variables
color_stoch_k_calls = '#ff6203'
color_stoch_d_calls = '#eaba9d'
color_stoch_k_puts = '#6d04cd'
color_stoch_d_puts = '#b9a6fc'
color_stoch_overbought = '#f2fd1b'
color_stoch_oversold = '#05ffa4'


# Updated color for Bollinger Bands for Calls
color_bb_close_calls = '#ff6203' 
color_bb_upper_band_calls = '#8c564b'
color_bb_lower_band_calls = '#ff7f0e'  # Orange
color_bb_bandwidth_calls = '#6d04cd'
color_bb_bollinger_percent_b_calls = '#d62728'  # Red

# Updated color for Bollinger Bands for Puts
color_bb_close_puts = '#6d04cd'  
color_bb_upper_band_puts = '#9467bd'  # Light purple
color_bb_lower_band_puts = '#1f77b4'  
color_bb_bandwidth_puts =  '#ff6203'  
color_bb_bollinger_percent_b_puts = '#bcbd22'  # Olive








# Callback to update graph with four EMAs (two for calls and two for puts)
@app.callback(
    Output('live-update-graph', 'figure'),
    [
        Input('interval-component', 'n_intervals'),
        Input('timeframe-input', 'value'),
        Input('ema-slider-calls1', 'value'),
        Input('ema-slider-calls2', 'value'),
        Input('ema-slider-puts1', 'value'),
        Input('ema-slider-puts2', 'value'),
        Input('main-legend-btn', 'n_clicks'),
        Input('toggle-rangebreak', 'value'),
        Input('timeframe2-dropdown', 'value')  # Connect dropdown to the callback
    ]
)
def update_graph(n, timeframe, ema_window_size_calls1, ema_window_size_calls2, ema_window_size_puts1, ema_window_size_puts2,legend_toggle_click,toggle_rangebreak_value,timeframe2):
    # Define rangebreak
    rangebreaks = [
        dict(bounds=["sat", "mon"]),  # Break between Saturday and Monday
        dict(pattern="hour", bounds=[15.5, 9.25])  # Break outside of 9:15am - 3:30pm
    ]

    # Check if 'remove' option is selected
    if 'remove' in toggle_rangebreak_value:
        rangebreaks = []  # No rangebreaks

    # Check if the legend should be shown or hidden
    show_legend = True if legend_toggle_click % 2 == 0 else False

    global current_candle_start_time, current_candle_open_calls, current_candle_high_calls, current_candle_low_calls
    global current_candle_open_puts, current_candle_high_puts, current_candle_low_puts
    global candle_data_calls, candle_data_puts
    
    global halt_fetching  # access global variable halt fetching

    # Define trading hours
    start_time = datetime.now().replace(hour=9, minute=10, second=0, microsecond=0)
    end_time = datetime.now().replace(hour=15, minute=40, second=0, microsecond=0)


    # Resample the historical data to the new timeframe
    resampled_data_calls = resample_candle_data(candle_data_calls, timeframe2)
    resampled_data_puts = resample_candle_data(candle_data_puts, timeframe2)

    current_time = datetime.now()

    # Check if current time is within trading hours
    # Fetch and process data only during trading hours
    if halt_fetching or not (start_time <= current_time <= end_time):

        if resampled_data_calls and resampled_data_puts:
            # Prepare historical data
            candle_times_calls = [candle['time'] for candle in resampled_data_calls]
            opens_calls = [candle['open'] for candle in resampled_data_calls]
            highs_calls = [candle['high'] for candle in resampled_data_calls]
            lows_calls = [candle['low'] for candle in resampled_data_calls]
            closes_calls = [candle['close'] for candle in resampled_data_calls]

            candle_times_puts = [candle['time'] for candle in resampled_data_puts]
            opens_puts = [candle['open'] for candle in resampled_data_puts]
            highs_puts = [candle['high'] for candle in resampled_data_puts]
            lows_puts = [candle['low'] for candle in resampled_data_puts]
            closes_puts = [candle['close'] for candle in resampled_data_puts]


            # Create DataFrame for EMA calculation
            df_candles_calls = pd.DataFrame({
                'time': candle_times_calls,
                'close': closes_calls
            })
            df_candles_puts = pd.DataFrame({
                'time': candle_times_puts,
                'close': closes_puts
            })

            # Calculate EMAs for calls
            df_candles_calls['EMA1'] = calculate_ema(df_candles_calls['close'], window_size=ema_window_size_calls1)
            df_candles_calls['EMA2'] = calculate_ema(df_candles_calls['close'], window_size=ema_window_size_calls2)

            # Calculate EMAs for puts
            df_candles_puts['EMA1'] = calculate_ema(df_candles_puts['close'], window_size=ema_window_size_puts1)
            df_candles_puts['EMA2'] = calculate_ema(df_candles_puts['close'], window_size=ema_window_size_puts2)

            # Create figure with historical candlestick data and EMA
            figure = {
                'data': [
                    go.Candlestick(
                        x=candle_times_calls,
                        open=opens_calls,
                        high=highs_calls,
                        low=lows_calls,
                        close=closes_calls,
                        name='Top 3 Calls Candlestick',
                        # Set body and wick colors for increasing candles (close > open)
    					increasing=dict(line=dict(color='green', width=2),   # Wick color
                    	fillcolor='lawngreen'),         # Body color
    					# Set body and wick colors for decreasing candles (close < open)
    					decreasing=dict(line=dict(color='firebrick',width=2),   # Wick color
                    	fillcolor='red'),            # Body color
                        # increasing_line_color='lawngreen',
                        # decreasing_line_color='firebrick',
                        opacity=0.8
                    ),
                    # EMA1 for calls
                    go.Scatter(
                        x=df_candles_calls['time'],
                        y=df_candles_calls['EMA1'],
                        mode='lines',
                        name=f'EMA {ema_window_size_calls1} Calls',
                        line=dict(color=color_ema1_calls, width=2)
                    ),
                    # EMA2 for calls
                    go.Scatter(
                        x=df_candles_calls['time'],
                        y=df_candles_calls['EMA2'],
                        mode='lines',
                        name=f'EMA {ema_window_size_calls2} Calls',
                        line=dict(color=color_ema2_calls, width=2)
                    ),
                    go.Candlestick(
                        x=candle_times_puts,
                        open=opens_puts,
                        high=highs_puts,
                        low=lows_puts,
                        close=closes_puts,
                        name='Top 3 Puts Candlestick',
                        increasing_line_color='turquoise',
                        decreasing_line_color='fuchsia',
                        opacity=0.8
                    ),
                    # EMA1 for puts
                    go.Scatter(
                        x=df_candles_puts['time'],
                        y=df_candles_puts['EMA1'],
                        mode='lines',
                        name=f'EMA {ema_window_size_puts1} Puts',
                        line=dict(color=color_ema1_puts, width=2)
                    ),
                    # EMA2 for puts
                    go.Scatter(
                        x=df_candles_puts['time'],
                        y=df_candles_puts['EMA2'],
                        mode='lines',
                        name=f'EMA {ema_window_size_puts2} Puts',
                        line=dict(color=color_ema2_puts, width=2)
                    )
                ],
                'layout': go.Layout(
                    showlegend=show_legend,
                	dragmode='pan',
                    title='Total_SellQuantity of Top(bytotalsell) - Historical Data',
                    xaxis=dict(
                        title='Time',
                        fixedrange=False,
                        autorange=True,
                        # range=[start_time, end_time],
                        rangebreaks=rangebreaks,  # Apply or remove rangebreaks,this is value beign fetched form button totoggle rangebreak 
                        rangeslider=dict(visible=False),
                        showgrid=True,
                        gridcolor='gray',
                        tickcolor='white',
                        titlefont=dict(color='white'),
                        tickfont=dict(color='white'),
                        domain=[0, .98]  #give more space to x-axis
                    ),
                    yaxis=dict(
                        title='Total Sell Quantity',
                        fixedrange=False,
                        autorange=True,
                        showgrid=True,
                        gridcolor='gray',
                        tickcolor='white',
                        titlefont=dict(color='white'),
                        tickfont=dict(color='white'),
                        side='right',  # Move y-axis to the right side
                        domain=[0, 1]  #give more space to y-axis
                    ),
                    hovermode='x unified',
                    hoverlabel=dict(
                        bgcolor='#2f2f2f',
                        font_size=12,
                        font_color='white',
                        bordercolor='gray',
                    ),
                    margin=dict(t=50, l=40, r=50, b=50),
                    plot_bgcolor='#1f1f1f',
                    paper_bgcolor='#1f1f1f',
                    font=dict(color='white'),
                    autosize=True,
                    uirevision='constant',
                )
            }
            return figure
        else:
            return go.Figure()


    
    # Fetch and process data only during trading hours
    data = fetch_option_chain_data(api_url)
    if data:
        df = process_option_chain_data(data)
        if df.empty:
            return go.Figure()
        
        total_calls_sell_quantity,total_puts_sell_quantity,top_calls, top_puts=calculate_top_3_sell_quantity(df)

        # Initialize the first candle if it's not started yet
        if current_candle_start_time is None:
            current_candle_start_time = current_time
            current_candle_open_calls = total_calls_sell_quantity
            current_candle_high_calls = total_calls_sell_quantity
            current_candle_low_calls = total_calls_sell_quantity
            current_candle_open_puts = total_puts_sell_quantity
            current_candle_high_puts = total_puts_sell_quantity
            current_candle_low_puts = total_puts_sell_quantity

        # Update high and low within the candle timeframe
        current_candle_high_calls = max(current_candle_high_calls, total_calls_sell_quantity)
        current_candle_low_calls = min(current_candle_low_calls, total_calls_sell_quantity)
        current_candle_high_puts = max(current_candle_high_puts, total_puts_sell_quantity)
        current_candle_low_puts = min(current_candle_low_puts, total_puts_sell_quantity)

        # Check if the current candle timeframe has completed
        if (current_time - current_candle_start_time) >= timedelta(seconds=timeframe):
            # Append the closed candles to the data
            candle_data_calls.append({
                'time': current_candle_start_time,
                'open': current_candle_open_calls,
                'high': current_candle_high_calls,
                'low': current_candle_low_calls,
                'close': total_calls_sell_quantity
            })
            candle_data_puts.append({
                'time': current_candle_start_time,
                'open': current_candle_open_puts,
                'high': current_candle_high_puts,
                'low': current_candle_low_puts,
                'close': total_puts_sell_quantity
            })

            # Save the updated historical data
            save_historical_data(candle_data_calls, candle_data_puts)

            # Start new candles
            current_candle_start_time = current_time
            current_candle_open_calls = total_calls_sell_quantity
            current_candle_high_calls = total_calls_sell_quantity
            current_candle_low_calls = total_calls_sell_quantity
            current_candle_open_puts = total_puts_sell_quantity
            current_candle_high_puts = total_puts_sell_quantity
            current_candle_low_puts = total_puts_sell_quantity

        # Prepare the data for the candlestick charts
        candle_times_calls = [candle['time'] for candle in resampled_data_calls]
        opens_calls = [candle['open'] for candle in resampled_data_calls]
        highs_calls = [candle['high'] for candle in resampled_data_calls]
        lows_calls = [candle['low'] for candle in resampled_data_calls]
        closes_calls = [candle['close'] for candle in resampled_data_calls]

        candle_times_puts = [candle['time'] for candle in resampled_data_puts]
        opens_puts = [candle['open'] for candle in resampled_data_puts]
        highs_puts = [candle['high'] for candle in resampled_data_puts]
        lows_puts = [candle['low'] for candle in resampled_data_puts]
        closes_puts = [candle['close'] for candle in resampled_data_puts]

        # Create DataFrame for calculating EMA
        df_candles_calls = pd.DataFrame({
            'time': candle_times_calls,
            'close': closes_calls
        })
        df_candles_puts = pd.DataFrame({
            'time': candle_times_puts,
            'close': closes_puts
        })

        # Calculate EMAs for calls
        df_candles_calls['EMA1'] = calculate_ema(df_candles_calls['close'], window_size=ema_window_size_calls1)
        df_candles_calls['EMA2'] = calculate_ema(df_candles_calls['close'], window_size=ema_window_size_calls2)

        # Calculate EMAs for puts
        df_candles_puts['EMA1'] = calculate_ema(df_candles_puts['close'], window_size=ema_window_size_puts1)
        df_candles_puts['EMA2'] = calculate_ema(df_candles_puts['close'], window_size=ema_window_size_puts2)

        # Create figure with candlestick charts and EMA
        figure = {
            'data': [
                # Candlestick for total call sell quantity
                go.Candlestick(
                    x=candle_times_calls,
                    open=opens_calls,
                    high=highs_calls,
                    low=lows_calls,
                    close=closes_calls,
                    name='Top 3 Calls Candlestick',
                    # Set body and wick colors for increasing candles (close > open)
                    increasing=dict(line=dict(color='green', width=2),   # Wick color
                    fillcolor='lawngreen'),         # Body color
                    # Set body and wick colors for decreasing candles (close < open)
                    decreasing=dict(line=dict(color='firebrick',width=2),   # Wick color
                    fillcolor='red'), 
                    # increasing_line_color='green',
                    # decreasing_line_color='red',
                    # increasing_fillcolor='green',
                    # decreasing_fillcolor='red',
                    opacity=0.8
                ),
                # EMA1 for calls
                go.Scatter(
                    x=df_candles_calls['time'],
                    y=df_candles_calls['EMA1'],
                    mode='lines',
                    name=f'EMA {ema_window_size_calls1} Calls',
                    line=dict(color=color_ema1_calls, width=2)
                ),
                # EMA2 for calls
                go.Scatter(
                    x=df_candles_calls['time'],
                    y=df_candles_calls['EMA2'],
                    mode='lines',
                    name=f'EMA {ema_window_size_calls2} Calls',
                    line=dict(color=color_ema2_calls, width=2)
                ),
                # Candlestick for total put sell quantity
                go.Candlestick(
                    x=candle_times_puts,
                    open=opens_puts,
                    high=highs_puts,
                    low=lows_puts,
                    close=closes_puts,
                    name='Top 3 Puts Candlestick',
                    increasing_line_color='turquoise',
                    decreasing_line_color='fuchsia',
                    # increasing_line_color='green',
                    # decreasing_line_color='red',
                    # increasing_fillcolor='green',
                    # decreasing_fillcolor='red',
                    opacity=0.8
                ),
                # EMA1 for puts
                go.Scatter(
                    x=df_candles_puts['time'],
                    y=df_candles_puts['EMA1'],
                    mode='lines',
                    name=f'EMA {ema_window_size_puts1} Puts',
                    line=dict(color=color_ema1_puts, width=2)
                ),
                # EMA2 for puts
                go.Scatter(
                    x=df_candles_puts['time'],
                    y=df_candles_puts['EMA2'],
                    mode='lines',
                    name=f'EMA {ema_window_size_puts2} Puts',
                    line=dict(color=color_ema2_puts, width=2)
                )
            ],
            'layout': go.Layout(
                showlegend=show_legend,
            	dragmode='pan',
                title='Total_SellQuantity of Top(bytotalsell)',
                xaxis=dict(
                    title='Time',
                    fixedrange=False,
                    autorange=True,
                    rangeslider=dict(visible=False),
                    # range=[start_time, end_time],
                    rangebreaks=rangebreaks,  # Apply or remove rangebreaks,this is value beign fetched form button totoggle rangebreak
                    showgrid=True,
                    gridcolor='gray',
                    tickcolor='white',
                    titlefont=dict(color='white'),
                    tickfont=dict(color='white'),
                    domain=[0, 0.98]  #give more space to x-axis
                ),
                yaxis=dict(
                    title='Total Sell Quantity',
                    fixedrange=False,
                    autorange=True,
                    showgrid=True,
                    gridcolor='gray',
                    tickcolor='white',
                    titlefont=dict(color='white'),
                    tickfont=dict(color='white'),
                    side='right',  # Move y-axis to the right side
                    domain=[0, 1]  #give more space to y-axis
                ),
                hovermode='x unified',
                hoverlabel=dict(
                    bgcolor='#2f2f2f',
                    font_size=12,
                    font_color='white',
                    bordercolor='gray',
                ),
                margin=dict(t=50, l=40, r=50, b=50),
                plot_bgcolor='#1f1f1f',
                paper_bgcolor='#1f1f1f',
                font=dict(color='white'),
                autosize=True,
                uirevision='constant',
            )
        }
        return figure
    else:
        print("Failed to fetch or process data")
        return go.Figure()

# Callback to show/hide UI elements
@app.callback(
    [Output('timeframe-container', 'style'),
     Output('ema-calls1-container', 'style'),
     Output('ema-calls2-container', 'style'),
     Output('ema-puts1-container', 'style'),
     Output('ema-puts2-container', 'style')],
    [Input('toggle-options', 'value')]
)
def toggle_ui_elements(toggle_values):
    if 'show' in toggle_values:
        return {'display': 'block'}, {'display': 'block'}, {'display': 'block'}, {'display': 'block'}, {'display': 'block'}
    else:
        return {'display': 'none'}, {'display': 'none'}, {'display': 'none'}, {'display': 'none'}, {'display': 'none'}


# subplot code

@app.callback(
    Output('subplot-graph', 'figure'),
    [Input('indicator-dropdown', 'value'),
     Input('interval-component', 'n_intervals'),
     Input('subplot-legend-btn', 'n_clicks'),
     Input('toggle-rangebreak', 'value'),
     Input('timeframe2-dropdown', 'value')  # Connect dropdown to the callback

    ]
)
def update_subplot(selected_indicator, n,subplot_legend_click,toggle_rangebreak_value,timeframe2):

	# Define rangebreak
    rangebreaks = [
        dict(bounds=["sat", "mon"]),  # Break between Saturday and Monday
        dict(pattern="hour", bounds=[15.5, 9.25])  # Break outside of 9:15am - 3:30pm
    ]

    # Check if 'remove' option is selected
    if 'remove' in toggle_rangebreak_value:
        rangebreaks = []  # No rangebreaks
     

    # Check if the legend should be shown or hidden
    show_legend_subplot = True if subplot_legend_click % 2 == 0 else False

    global candle_data_calls, candle_data_puts

    # Resample the historical data to the new timeframe
    resampled_data_calls = resample_candle_data(candle_data_calls, timeframe2)
    resampled_data_puts = resample_candle_data(candle_data_puts, timeframe2)


    def save_rsi_to_csv(times, rsi_calls, rsi_puts):
        
        rsi_data = pd.DataFrame({
            'time': times,
            'rsi_call': rsi_calls,
            'rsi_puts': rsi_puts
        })
        rsi_data.to_csv('rsi_data.csv', index=False)


    def save_macd_to_csv(times, macd_calls, macd_puts):
        
        macd_data = pd.DataFrame({
           'time': times,
           'macd_call':  macd_calls,
           'macd_puts': macd_puts
           
         })

        # Save the DataFrame to a CSV file
        macd_data.to_csv('macd_data.csv', index=False)

    def save_stoch_to_csv(times, stoch_k_calls, stoch_k_puts):
        
        
        stoch_data = pd.DataFrame({
           'time': times,
           '%K_calls': stoch_k_calls,
           # '%D_calls': stoch_d_calls,
           '%K_Puts': stoch_k_puts
           # '%D_Puts': stoch_d_puts
         })

        # Save the DataFrame to a CSV file
        stoch_data.to_csv('stochastic_data.csv', index=False)


    def save_bb_to_csv(times,sma_calls, upper_band_calls, lower_band_calls, bandwidth_calls, bollinger_percent_b_calls,sma_puts, upper_band_puts, lower_band_puts, bandwidth_puts, bollinger_percent_b_puts):
        
        
        bb_data = pd.DataFrame({
           'time': times,
           'sma_calls': sma_calls,
           'upper_band_calls': upper_band_calls,
           'lower_band_calls': lower_band_calls,
           'bandwidth_calls': bandwidth_calls,
           'bollinger_percent_b_calls': bollinger_percent_b_calls,
           'sma_puts': sma_puts,
           'upper_band_puts': upper_band_puts,
           'lower_band_puts': lower_band_puts,
           'bandwidth_puts': bandwidth_puts,
           'bollinger_percent_b_puts': bollinger_percent_b_puts
         })

        # Save the DataFrame to a CSV file
        bb_data.to_csv('bolliger_band_data.csv', index=False)

    

    if resampled_data_calls and resampled_data_puts:
        closes_calls = [candle['close'] for candle in resampled_data_calls]
        highs_calls = [candle['high'] for candle in resampled_data_calls]
        lows_calls = [candle['low'] for candle in resampled_data_calls]
        times_calls = [candle['time'] for candle in resampled_data_calls]
        df_candles_calls = pd.DataFrame({'close': closes_calls, 'high': highs_calls, 'low': lows_calls,'time': times_calls})

        closes_puts = [candle['close'] for candle in resampled_data_puts]
        highs_puts = [candle['high'] for candle in resampled_data_puts]
        lows_puts = [candle['low'] for candle in resampled_data_puts]
        times_puts = [candle['time'] for candle in resampled_data_puts]
        df_candles_puts = pd.DataFrame({'close': closes_puts, 'high': highs_puts, 'low': lows_puts,'time': times_puts})

        

        df_candles_calls['RSI'] = calculate_rsi(df_candles_calls['close'], window_size=14)
        df_candles_puts['RSI'] = calculate_rsi(df_candles_puts['close'], window_size=14)


        save_rsi_to_csv(df_candles_calls['time'], df_candles_calls['RSI'], df_candles_puts['RSI'])

        if selected_indicator == 'RSI':
            


            
            subplot_figure = {
                'data': [
                    # RSI for Calls
                    go.Scatter(
                        x=times_calls,
                        y=df_candles_calls['RSI'],
                        mode='lines',
                        name='RSI Calls',
                        line=dict(color=color_rsi_calls, width=2)
                    ),
                    # RSI for Puts
                    go.Scatter(
                        x=times_puts,
                        y=df_candles_puts['RSI'],
                        mode='lines',
                        name='RSI Puts',
                        line=dict(color=color_rsi_puts, width=2)
                    ),
                    # Overbought level (70)
                    go.Scatter(
                        x=[times_calls[0], times_calls[-1]],
                        y=[70, 70],
                        mode='lines',
                        name='Overbought (70)',
                        line=dict(color=color_overbought, width=1, dash='dash')
                    ),
                    # Oversold level (30)
                    go.Scatter(
                        x=[times_calls[0], times_calls[-1]],
                        y=[30, 30],
                        mode='lines',
                        name='Oversold (30)',
                        line=dict(color=color_oversold, width=1, dash='dash')
                    ),
                    # Add a 50 line for rsi 
                    go.Scatter(
                        x=[times_calls[0], times_calls[-1]],
                        y=[50, 50],
                        mode='lines',
                        name='50 rsi',
                        line=dict(color='fuchsia', width=2, dash='dash')
                    )
                ],
                'layout': go.Layout(
                    #this lines were not visible so the below code fixed it .
                	shapes=[
				        # Overbought level (70)
				        dict(type='line', xref='paper', x0=0, x1=1, yref='y', y0=70, y1=70,
				             line=dict(color=color_overbought, width=1, dash='dash'), layer="above"),
				        # Oversold level (30)
				        dict(type='line', xref='paper', x0=0, x1=1, yref='y', y0=30, y1=30,
				             line=dict(color=color_oversold, width=1, dash='dash'), layer="above"),
				        # RSI 50 line
				        dict(type='line', xref='paper', x0=0, x1=1, yref='y', y0=50, y1=50,
				             line=dict(color='fuchsia', width=2, dash='dash'), layer="above")
				    ],
                    showlegend=show_legend_subplot,
                	dragmode='pan',
                    
                    xaxis=dict(
                        title='Time',
                        showgrid=True,
                        gridcolor='gray',
                        # Break from 3:30 PM to the next day's 9:15 AM
                        rangebreaks=rangebreaks,  # Apply or remove rangebreaks,this is value beign fetched form button totoggle rangebreak
                        # Add x-axis crosshair (spike)
                        showspikes=True,
                        spikemode='across',
                        spikesnap='cursor',
                        spikedash='solid',
                        spikethickness=1,
                        spikecolor='gray',
                        domain=[0, .98]
                    ),
                    yaxis=dict(
                        title='RSI',
                        showgrid=True,
                        gridcolor='gray',
                        range=[0, 100],  # Fixed range for RSI
                        showticklabels=True,
                        tickformat='.2f',
                        side='right',
                        # Add y-axis crosshair (spike)
                        showspikes=True,
                        spikemode='across',
                        spikesnap='cursor',
                        spikethickness=1,
                        spikecolor='gray',
                        domain=[0, 1]
                    ),
                    hovermode='x unified',
                    hoverlabel=dict(
                        bgcolor='#2f2f2f',
                        font_size=12,
                        font_color='white',
                        bordercolor='gray',
                    ),
                    plot_bgcolor='#1f1f1f',
                    paper_bgcolor='#1f1f1f',
                    font=dict(color='white'),
                    margin=dict(t=50, l=40, r=50, b=50),
                    uirevision='constant',  # Preserve zoom/pan
                    spikedistance=-1,  # Activate crosshair on hover
                )
            }

        macd_calls, signal_calls, hist_calls = calculate_macd(df_candles_calls['close'])
        macd_puts, signal_puts, hist_puts = calculate_macd(df_candles_puts['close'])

        save_macd_to_csv(df_candles_calls['time'], macd_calls, macd_puts)

        if selected_indicator=='MACD':

            subplot_figure = {
                'data': [
                    # MACD for Calls
                    go.Scatter(
                        x=times_calls,
                        y=macd_calls,
                        mode='lines',
                        name='MACD Calls',
                        line=dict(color=color_ema2_calls, width=2)
                    ),
                    # Signal Line for Calls
                    go.Scatter(
                        x=times_calls,
                        y=signal_calls,
                        mode='lines',
                        name='Signal Calls',
                        line=dict(color=color_ema1_calls, width=2, dash='dash')
                    ),
                    # Histogram for Calls
                    go.Bar(
                        x=times_calls,
                        y=hist_calls,
                        name='Histogram Calls',
                        marker=dict(color=['green' if val >= 0 else 'red' for val in hist_calls]),
                        opacity=0.5
                    ),
                    # MACD for Puts
                    go.Scatter(
                        x=times_puts,
                        y=macd_puts,
                        mode='lines',
                        name='MACD Puts',
                        line=dict(color=color_ema2_puts, width=2)
                    ),
                    # Signal Line for Puts
                    go.Scatter(
                        x=times_puts,
                        y=signal_puts,
                        mode='lines',
                        name='Signal Puts',
                        line=dict(color=color_ema1_puts, width=2, dash='dash')
                    ),
                    # Histogram for Puts
                    go.Bar(
                        x=times_puts,
                        y=hist_puts,
                        name='Histogram Puts',
                        marker=dict(color=[color_torquoise if val >= 0 else color_faschuia for val in hist_puts]),
                        opacity=0.5
                    ),
                    # Add a zero line for MACD
                    go.Scatter(
                        x=[times_calls[0], times_calls[-1]],
                        y=[0, 0],
                        mode='lines',
                        name='Zero Line',
                        line=dict(color='gray', width=1, dash='dash')
                    )
                ],
                'layout': go.Layout(

                	#this lines were not visible so the below code fixed it .
                	shapes=[
				        # zero line macd
				        dict(type='line', xref='paper', x0=0, x1=1, yref='y', y0=0, y1=0,
				             line=dict(color=color_macd_zero_line, width=2, dash='dashdot'), layer="above")
				    ],

                    showlegend=show_legend_subplot,
                	dragmode='pan',

                    title='MACD (12, 26, 9) for Calls and Puts',
                    xaxis=dict(
                        title='Time',
                        showgrid=True,
                        gridcolor='gray',
                        # Break from 3:30 PM to the next day's 9:15 AM
                        rangebreaks=rangebreaks,  # Apply or remove rangebreaks,this is value beign fetched form button totoggle rangebreak
                        showspikes=True,
                        spikemode='across',
                        spikesnap='cursor',
                        spikethickness=1,
                        spikecolor='gray',
                        domain=[0, .98]
                    ),
                    yaxis=dict(
                        title='MACD',
                        showgrid=True,
                        gridcolor='gray',
                        showticklabels=True,
                        tickformat='.2f',
                        side='right',
                        showspikes=True,
                        spikemode='across',
                        spikesnap='cursor',
                        spikethickness=1,
                        spikecolor='gray',
                        domain=[0, 1]
                    ),
                    hovermode='x unified',
                    hoverlabel=dict(
                        bgcolor='#2f2f2f',
                        font_size=12,
                        font_color='white',
                        bordercolor='gray',
                    ),
                    plot_bgcolor='#1f1f1f',
                    paper_bgcolor='#1f1f1f',
                    font=dict(color='white'),
                    margin=dict(t=50, l=40, r=50, b=50),
                    uirevision='constant',
                    spikedistance=-1,
                )
            }

        # Calculate Stochastic Oscillator for both Calls and Puts
        stoch_k_calls, stoch_d_calls = calculate_stochastic(df_candles_calls)
        stoch_k_puts, stoch_d_puts = calculate_stochastic(df_candles_puts)

        save_stoch_to_csv(df_candles_calls['time'], stoch_k_calls,stoch_k_puts)

        if selected_indicator == 'Stochastic':
            


            subplot_figure = {
                'data': [
                    # %K for Calls
                    go.Scatter(
                        x=times_calls,
                        y=stoch_k_calls,
                        mode='lines',
                        name='%K Calls',
                        line=dict(color=color_stoch_k_calls, width=2)
                    ),
                    # %D for Calls
                    go.Scatter(
                        x=times_calls,
                        y=stoch_d_calls,
                        mode='lines',
                        name='%D Calls',
                        line=dict(color=color_stoch_d_calls, width=2, dash='dash')
                    ),
                    # %K for Puts
                    go.Scatter(
                        x=times_puts,
                        y=stoch_k_puts,
                        mode='lines',
                        name='%K Puts',
                        line=dict(color=color_stoch_k_puts, width=2)
                    ),
                    # %D for Puts
                    go.Scatter(
                        x=times_puts,
                        y=stoch_d_puts,
                        mode='lines',
                        name='%D Puts',
                        line=dict(color=color_stoch_d_puts, width=2, dash='dash')
                    ),
                    # Overbought and Oversold levels
                    go.Scatter(
                        x=[times_calls[0], times_calls[-1]],
                        y=[80, 80],
                        mode='lines',
                        name='Overbought (80)',
                        line=dict(color=color_stoch_overbought, width=1, dash='dash')
                    ),
                    go.Scatter(
                        x=[times_calls[0], times_calls[-1]],
                        y=[20, 20],
                        mode='lines',
                        name='Oversold (20)',
                        line=dict(color=color_stoch_oversold, width=1, dash='dash')
                    )
                ],
                'layout': go.Layout(
                    showlegend=show_legend_subplot,
                    dragmode='pan',
                    xaxis=dict(
                        title='Time',
                        showgrid=True,
                        gridcolor='gray',
                        # Break from 3:30 PM to the next day's 9:15 AM
                        rangebreaks=rangebreaks,  # Apply or remove rangebreaks,this is value beign fetched form button totoggle rangebreak
                        showspikes=True,
                        spikemode='across',
                        spikesnap='cursor',
                        spikethickness=1,
                        spikecolor='gray',
                        domain=[0, .98]
                    ),
                    yaxis=dict(
                        title='Stochastic Oscillator',
                        showgrid=True,
                        gridcolor='gray',
                        range=[0, 100],
                        showticklabels=True,
                        tickformat='.2f',
                        side='right',
                        showspikes=True,
                        spikemode='across',
                        spikesnap='cursor',
                        spikethickness=1,
                        spikecolor='gray',
                        domain=[0, 1]
                    ),
                    hovermode='x unified',
                    hoverlabel=dict(
                        bgcolor='#2f2f2f',
                        font_size=12,
                        font_color='white',
                        bordercolor='gray',
                    ),
                    plot_bgcolor='#1f1f1f',
                    paper_bgcolor='#1f1f1f',
                    font=dict(color='white'),
                    margin=dict(t=50, l=40, r=50, b=50),
                    uirevision='constant',
                    spikedistance=-1,
                )
            }
        
        # Calculate for Calls
        sma_calls, upper_band_calls, lower_band_calls, bandwidth_calls, bollinger_percent_b_calls = calculate_bollinger_enhancements(df_candles_calls['close'])
            
        # Calculate for Puts
        sma_puts, upper_band_puts, lower_band_puts, bandwidth_puts, bollinger_percent_b_puts = calculate_bollinger_enhancements(df_candles_puts['close'])



        #saving bb data to csv
        save_bb_to_csv(df_candles_calls['time'],sma_calls, upper_band_calls, lower_band_calls, bandwidth_calls, bollinger_percent_b_calls,sma_puts, upper_band_puts, lower_band_puts, bandwidth_puts, bollinger_percent_b_puts)
         
        if selected_indicator == 'Bollinger Bands':
            subplot_figure = {
                'data': [
                    # --- CALLS ---
                    # Close price for Calls
                    go.Scatter(
                        x=times_calls,
                        y=df_candles_calls['close'],
                        mode='lines',
                        name='Close Price Calls',
                        line=dict(color=color_bb_close_calls, width=2)
                    ),
                    # Bollinger Upper Band for Calls
                    go.Scatter(
                        x=times_calls,
                        y=upper_band_calls,
                        mode='lines',
                        name='Upper Band Calls',
                        line=dict(color=color_bb_upper_band_calls, width=1, dash='dash')
                    ),
                    # Bollinger Lower Band for Calls
                    go.Scatter(
                        x=times_calls,
                        y=lower_band_calls,
                        mode='lines',
                        name='Lower Band Calls',
                        line=dict(color=color_bb_lower_band_calls, width=1, dash='dash')
                    ),
                    # Bollinger Bandwidth Calls
                    go.Scatter(
                        x=times_calls,
                        y=bandwidth_calls,
                        mode='lines',
                        name='Bandwidth Calls',
                        line=dict(color=color_bb_bandwidth_calls, width=1),
                        yaxis='y2'  # To use a second axis for Bandwidth
                    ),
                    # Bollinger %B Calls
                    go.Scatter(
                        x=times_calls,
                        y=bollinger_percent_b_calls,
                        mode='lines',
                        name='Bollinger %B Calls',
                        line=dict(color=color_bb_bollinger_percent_b_calls, width=1),
                        yaxis='y2'  # Use second axis for Bollinger %B
                    ),

                    # --- PUTS ---
                    # Close price for Puts
                    go.Scatter(
                        x=times_puts,
                        y=df_candles_puts['close'],
                        mode='lines',
                        name='Close Price Puts',
                        line=dict(color=color_bb_close_puts, width=2)
                    ),
                    # Bollinger Upper Band for Puts
                    go.Scatter(
                        x=times_puts,
                        y=upper_band_puts,
                        mode='lines',
                        name='Upper Band Puts',
                        line=dict(color=color_bb_upper_band_puts, width=1, dash='dash')
                    ),
                    # Bollinger Lower Band for Puts
                    go.Scatter(
                        x=times_puts,
                        y=lower_band_puts,
                        mode='lines',
                        name='Lower Band Puts',
                        line=dict(color=color_bb_lower_band_puts, width=1, dash='dash')
                    ),
                    # Bollinger Bandwidth Puts
                    go.Scatter(
                        x=times_puts,
                        y=bandwidth_puts,
                        mode='lines',
                        name='Bandwidth Puts',
                        line=dict(color=color_bb_bandwidth_puts, width=1),
                        yaxis='y2'  # To use a second axis for Bandwidth
                    ),
                    # Bollinger %B Puts
                    go.Scatter(
                        x=times_puts,
                        y=bollinger_percent_b_puts,
                        mode='lines',
                        name='Bollinger %B Puts',
                        line=dict(color=color_bb_bollinger_percent_b_puts, width=1),
                        yaxis='y2'  # Use second axis for Bollinger %B
                    )
                ],
                'layout': go.Layout(
                    showlegend=show_legend_subplot,
                    dragmode='pan',
                    title='Enhanced Bollinger Bands for Calls and Puts',
                    xaxis=dict(
                        title='Time',
                        showgrid=True,
                        gridcolor='gray',
                        # Break from 3:30 PM to the next day's 9:15 AM
                        rangebreaks=rangebreaks,  # Apply or remove rangebreaks,this is value beign fetched form button totoggle rangebreak
                        showspikes=True,
                        spikemode='across',
                        spikesnap='cursor',
                        spikethickness=1,
                        spikecolor='gray'
                    ),
                    yaxis=dict(
                        title='Price',
                        showgrid=True,
                        gridcolor='gray',
                        showticklabels=True,
                        tickformat='.2f',
                        showspikes=True,
                        spikemode='across',
                        spikesnap='cursor',
                        spikethickness=1,
                        spikecolor='gray',
                        side='right',
                    ),
                    yaxis2=dict(
                        title='Bandwidth / %B',
                        overlaying='y',
                        side='left',
                        showgrid=False
                    ),
                    hovermode='x unified',
                    hoverlabel=dict(
                        bgcolor='#2f2f2f',
                        font_size=12,
                        font_color='white',
                        bordercolor='gray',
                    ),
                    plot_bgcolor='#1f1f1f',
                    paper_bgcolor='#1f1f1f',
                    font=dict(color='white'),
                    margin=dict(t=50, l=40, r=50, b=50),
                    uirevision='constant',
                    spikedistance=-1,
                )
            }

        return subplot_figure

    return go.Figure()


# JavaScript code for fullscreen toggles
app.clientside_callback(
    """
    function(n_clicks_main, n_clicks_sub) {
        const mainContainer = document.getElementById('main-container');
        const subplotContainer = document.getElementById('subplot-container');
        const mainGraph = document.getElementById('live-update-graph');
        const subplotGraph = document.getElementById('subplot-graph');

        // Handle main plot fullscreen toggle
        if (n_clicks_main % 2 === 1) {
            if (mainContainer.requestFullscreen) {
                mainContainer.requestFullscreen();
            } else if (mainContainer.mozRequestFullScreen) { // Firefox
                mainContainer.mozRequestFullScreen();
            } else if (mainContainer.webkitRequestFullscreen) { // Chrome, Safari, Opera
                mainContainer.webkitRequestFullscreen();
            } else if (mainContainer.msRequestFullscreen) { // IE/Edge
                mainContainer.msRequestFullscreen();
            }
            mainContainer.style.height = '100vh';  // Expand height
            mainGraph.style.height = '100vh';       // Increase graph height
            subplotContainer.style.display = 'none';  // Hide subplot
        } else {
            if (document.exitFullscreen) {
                document.exitFullscreen();
            }
            mainContainer.style.height = '75vh';  // Reset to original height
            mainGraph.style.height = '75vh';       // Reset graph height
            subplotContainer.style.display = 'block';  // Show subplot again
        }

        // Handle subplot fullscreen toggle
        if (n_clicks_sub % 2 === 1) {
            if (subplotContainer.requestFullscreen) {
                subplotContainer.requestFullscreen();
            } else if (subplotContainer.mozRequestFullScreen) { // Firefox
                subplotContainer.mozRequestFullScreen();
            } else if (subplotContainer.webkitRequestFullscreen) { // Chrome, Safari, Opera
                subplotContainer.webkitRequestFullscreen();
            } else if (subplotContainer.msRequestFullscreen) { // IE/Edge
                subplotContainer.msRequestFullscreen();
            }
            subplotContainer.style.height = '100vh';  // Expand height
            subplotGraph.style.height = '100vh';       // Increase graph height
            mainContainer.style.display = 'none';  // Hide main plot
        } else {
            if (document.exitFullscreen) {
                document.exitFullscreen();
            }
            subplotContainer.style.height = '40vh';  // Reset to original height
            subplotGraph.style.height = '40vh';       // Reset graph height
            mainContainer.style.display = 'block';  // Show main plot again
        }

        return [n_clicks_main, n_clicks_sub];
    }
    """,
    Output('main-fullscreen-btn', 'n_clicks'),
    Output('subplot-fullscreen-btn', 'n_clicks'),
    Input('main-fullscreen-btn', 'n_clicks'),
    Input('subplot-fullscreen-btn', 'n_clicks')
)



# Main function to start the app and load historical data
def main():
    global api_url
    api_url = 'https://www.nseindia.com/api/option-chain-indices?symbol=NIFTY'

    global halt_fetching
    # Prompt user for y or n input
    user_input = input("Is today a holiday? Do you want to halt data fetching? (y/n): ").strip().lower()

    # Save as True if user says 'y', False otherwise
    halt_fetching = True if user_input == 'y' else False

    # Prompt the user to enter the port number
    port = input("Please enter the port number to run the app (default: 8050): ")
    
    # Validate and set default port if empty
    if not port:
        port = 8050
    else:
        port = int(port)
    
    app.run_server(debug=True, port=port)

if __name__ == "__main__":
    main()
