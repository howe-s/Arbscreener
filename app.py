import os
import math
import sys
import time

# Add the current directory to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from flask import (
    Flask,
    render_template,
    request,
    jsonify,
)
from werkzeug.exceptions import HTTPException
from flask_caching import Cache
import logging
from dotenv import load_dotenv
import requests

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# RUN FLASK
app = Flask(__name__)

# Single configuration block for all app settings
app.config.update(
    SECRET_KEY=os.getenv('SECRET_KEY', 'your-secret-key-here'),
    STATIC_FOLDER='static',
    CACHING=True,
    CACHE_TYPE='SimpleCache'  # Use string identifier with capital 'S'
)

logger.info("App configuration complete")

# Error handlers
@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal Server Error: {error}")
    return jsonify({"error": "Internal Server Error"}), 500

@app.errorhandler(404)
def not_found_error(error):
    if request.path != '/.well-known/appspecific/com.chrome.devtools.json':
        logger.warning('Not found: %s', request.path)
    return jsonify({"error": "Not Found", "details": str(error)}), 404

@app.errorhandler(Exception)
def handle_exception(error):
    if isinstance(error, HTTPException):
        return error
    logger.error(f"Unhandled Exception: {error}", exc_info=True)
    return jsonify({"error": "Internal Server Error"}), 500

# Initialize cache with the updated configuration
cache = Cache(app)
logger.info("Cache initialized")


# APPLICATION ROUTES
@app.route('/favicon.ico')
def favicon():
    return app.send_static_file('favicon.svg')


@app.route('/bnb')
def bnb_page():
    return render_template('bnb.html')


@app.route('/api/bnb/status')
def bnb_status():
    try:
        from bnb.service import status
        return jsonify(status())
    except Exception as e:
        logger.error(f"BNB status failed: {e}")
        return jsonify({"error": str(e)}), 502


@app.route('/api/bnb/scan', methods=['POST'])
def bnb_scan():
    try:
        from bnb.service import run_scan, ensure_executor
        payload = request.get_json(silent=True) or {}
        ensure_executor()
        result = run_scan(
            min_profit=payload.get('min_profit_usd'),
            notional=payload.get('trade_usd'),
        )
        return jsonify(result)
    except Exception as e:
        logger.error(f"BNB scan failed: {e}")
        return jsonify({"error": str(e)}), 502


@app.route('/api/bnb/resimulate', methods=['POST'])
def bnb_resimulate():
    try:
        from bnb.service import resimulate
        payload = request.get_json(silent=True) or {}
        return jsonify(resimulate(payload.get('route_id'), payload.get('min_profit_usd')))
    except Exception as e:
        logger.error(f"BNB resimulate failed: {e}")
        return jsonify({"error": str(e)}), 400


@app.route('/api/bnb/build', methods=['POST'])
def bnb_build():
    try:
        from bnb.service import build_execution, get_route, resimulate
        payload = request.get_json(silent=True) or {}
        checked = resimulate(payload.get('route_id'), payload.get('min_profit_usd'))
        if not checked.get('ok'):
            return jsonify(checked), 409
        built = build_execution(checked['route'], payload.get('account'), payload.get('use_flash'))
        return jsonify(built)
    except Exception as e:
        logger.error(f"BNB build failed: {e}")
        return jsonify({"error": str(e)}), 400


@app.route('/api/bnb/fork-send', methods=['POST'])
def bnb_fork_send():
    """Submit a transaction through the local fork node. No private key is accepted."""
    try:
        from bnb.config import assert_fork_rpc, FORK_DEMO_ACCOUNT
        from bnb.rpc import connect
        assert_fork_rpc()
        tx = request.get_json(silent=True) or {}
        if (tx.get('from') or '').lower() != FORK_DEMO_ACCOUNT.lower():
            return jsonify({"error": "Fork demo send is limited to the local Anvil account."}), 403
        if any(key in tx for key in ('privateKey', 'private_key', 'mnemonic')):
            return jsonify({"error": "Private keys are not accepted."}), 400
        w3 = connect(require_fork=True)
        payload = {
            'from': tx['from'],
            'to': tx['to'],
            'data': tx['data'],
            'gas': int(tx['gas'], 16) if isinstance(tx['gas'], str) else int(tx['gas']),
            'gasPrice': int(tx['gasPrice'], 16) if isinstance(tx['gasPrice'], str) else int(tx['gasPrice']),
            'value': 0,
        }
        tx_hash = w3.eth.send_transaction(payload)
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
        return jsonify({"hash": tx_hash.hex(), "status": receipt['status']})
    except Exception as e:
        logger.error(f"BNB fork send failed: {e}")
        return jsonify({"error": str(e)}), 400


@app.route('/', methods=['GET', 'POST'])
def index():
    logger.info("Handling request to index route")
    try:
        return render_template(
            'index.html', 
            is_logged_in=False,
            arbitrage_opportunities=[]
        )
    except Exception as e:
        logger.error(f"Error in index route: {e}")
        return jsonify({"error": "Internal Server Error"}), 500

@app.route('/landing_page_data', methods=['POST'])
def fetch_arbitrage_opportunities():
    logger.info("Handling request to fetch arbitrage opportunities")
    try:
        from utils.main_utils import process_arbitrage_data

        try:
            investment_amount = float(request.form.get('initial_investment', 10000))
            slippage_rate = float(request.form.get('slippage', 0.0005))
            transaction_fee = float(request.form.get('fee_percentage', 0.0003))
        except (TypeError, ValueError):
            return jsonify(error='Investment, slippage and fee must be numbers.'), 400
        if not all(math.isfinite(v) for v in (investment_amount, slippage_rate, transaction_fee)) or investment_amount <= 0 or not 0 <= slippage_rate < 1 or not 0 <= transaction_fee < 1:
            return jsonify(error='Investment must be positive; slippage and fee must be fractions from 0 to less than 1.'), 400
        contract_address = request.form.get('search', '').strip() or '7vfCXTUXx5WJV5JADk17DUJ4ksgau7utNKj4b963voxs'
        if len(contract_address) < 2:
            return jsonify(error='Search query must be at least 2 characters.'), 400

        logger.debug(f"Processing request with parameters: investment={investment_amount}, slippage={slippage_rate}, fee={transaction_fee}, contract={contract_address}")

        arbitrage_results = process_arbitrage_data(
            None,  # No user portfolio needed 
            investment_amount, 
            slippage_rate, 
            transaction_fee, 
            search_address=contract_address,
            include_unprofitable=request.form.get('include_unprofitable') == 'true'
        )
        
        return jsonify(arbitrage_results), 200
    except requests.RequestException as e:
        logger.error(f"Market data request failed: {e}")
        return jsonify({"error": "Market data is unavailable. Please try again."}), 502
    except Exception as e:
        logger.error(f"Error in fetch_arbitrage_opportunities: {e}")
        return jsonify({"error": "Internal Server Error"}), 500

from utils.main_utils import client_handler
@app.route('/get_logs', methods=['GET'])
def get_logs():
    try:
        logs = client_handler.get_logs()
        return jsonify(logs)
    except Exception as e:
        logger.error(f"Error in get_logs: {e}")
        return jsonify({"error": "Internal Server Error"}), 500

# Health check endpoint
@app.route('/health')
def health_check():
    try:
        return jsonify({
            "status": "healthy",
            "timestamp": time.time()
        })
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return jsonify({
            "status": "unhealthy",
            "error": str(e),
            "timestamp": time.time()
        }), 500


if __name__ == '__main__':
    try:
        # Use PORT environment variable for Railway
        port = int(os.getenv('PORT', 8080))
        logger.info(f"Starting application on port {port}")
        app.run(host='0.0.0.0', port=port)
    except Exception as e:
        logger.critical(f"Failed to start application: {e}", exc_info=True)
        raise

