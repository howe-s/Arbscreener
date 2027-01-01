const dollars = value => Number.isFinite(value) ? new Intl.NumberFormat('en-US', {style:'currency', currency:'USD', maximumFractionDigits:2}).format(value) : '—';
const short = value => value ? value.slice(0, 8) + '…' + value.slice(-6) : '';

function startBnbPage() {
  const scanButton = document.querySelector('#scan-button');
  const message = document.querySelector('#message');
  const list = document.querySelector('#routes');
  let routes = [];
  let scannedAt = 0;
  let staleAfter = 8;
  let account = null;
  let status = null;

  function setMessage(text, isError) {
    message.className = isError ? 'error' : '';
    message.textContent = text;
  }

  async function refreshStatus() {
    const response = await fetch('/api/bnb/status');
    status = await response.json();
    staleAfter = status.stale_after_seconds || 8;
    document.querySelector('#chain-status').textContent =
      `Fork RPC ${status.rpc} · chain ${status.chain_id} · block ${status.block_number}` +
      (status.executor ? ` · executor ${short(status.executor)}` : ' · executor not deployed yet') +
      (account ? ` · wallet ${short(account)}` : '');
  }

  function ageSeconds(route) {
    return Math.max(0, Date.now() / 1000 - (route.simulated_at || scannedAt));
  }

  function render() {
    document.querySelector('#result-count').textContent = routes.length
      ? `${routes.length} routes clear the floor · all figures are simulated`
      : 'No route currently clears the configured floor.';
    if (!routes.length) {
      list.innerHTML = `<div class="empty-state"><h3>No profitable route on this block.</h3><p>Candidates were simulated. None cleared fees, price impact, gas and the USD floor.</p></div>`;
      return;
    }
    list.innerHTML = routes.map(route => {
      const age = ageSeconds(route);
      const stale = age >= staleAfter;
      const legs = route.legs.map((leg, i) => `<tr>
        <td>${i + 1}</td>
        <td>${leg.dex}<br>${leg.pair}<br><code>${leg.pool}</code></td>
        <td>${leg.amount_in_human.toPrecision(8)} ${leg.token_in_symbol}</td>
        <td>${leg.amount_out_human.toPrecision(8)} ${leg.token_out_symbol}</td>
        <td>${leg.fee_bps} bps<br>${leg.fee_human.toPrecision(6)} ${leg.token_in_symbol}</td>
        <td>${(leg.price_impact_bps / 100).toFixed(3)}%<br>slip ${(leg.slippage_bps / 100).toFixed(3)}%</td>
      </tr>`).join('');
      return `<article class="route-card ${stale ? 'stale' : ''}" data-id="${route.id}">
        <div class="route-head">
          <div>
            <span class="badge">${stale ? 'STALE' : 'PROFITABLE'}</span>
            <h3>${route.start_symbol} · ${route.kind}</h3>
            <p class="route-meta">Block ${route.block_number} · start ${route.amount_in_usd} USD · ${route.legs.map(l => l.dex).join(' → ')}</p>
            <p class="freshness ${stale ? 'stale' : 'ok'}">Fresh for ${Math.max(0, staleAfter - age).toFixed(1)}s · age ${age.toFixed(1)}s</p>
          </div>
          <div class="profit-block">
            <p class="profit-caption">NET PROFIT AFTER GAS</p>
            <strong class="net-profit">${dollars(route.net_profit_usd)}</strong>
            <p class="profit-note">Gross ${dollars(route.gross_profit_usd)} · gas ${dollars(route.gas_usd)}</p>
          </div>
        </div>
        <div class="proof">
          <table>
            <thead><tr><th>Leg</th><th>Pool</th><th>In</th><th>Out</th><th>Fee</th><th>Impact</th></tr></thead>
            <tbody>${legs}</tbody>
          </table>
          <p class="detail-copy">Start ${route.amount_in_human || ''} Floor minProfit ${dollars(route.min_profit_usd)}. Executor reverts if the final ${route.start_symbol} balance is below start + minProfit.</p>
        </div>
        <div class="approve-row">
          <button type="button" data-approve="${route.id}" ${stale ? 'disabled' : ''}>Approve</button>
          <span>${stale ? 'Stale. Scan again before signing.' : 'Re-simulates at the latest block, then asks your wallet to sign.'}</span>
        </div>
      </article>`;
    }).join('');
  }

  async function scan() {
    scanButton.disabled = true;
    setMessage('Reading pools and simulating routes at the latest block…');
    try {
      const response = await fetch('/api/bnb/scan', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          min_profit_usd: Number(document.querySelector('#min-profit').value),
          trade_usd: Number(document.querySelector('#trade-usd').value),
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Scan failed');
      routes = result.routes || [];
      scannedAt = result.scanned_at;
      document.querySelector('#metric-candidates').textContent = result.candidates;
      document.querySelector('#metric-cleared').textContent = result.cleared;
      document.querySelector('#metric-best').textContent = dollars(result.best_net_usd);
      document.querySelector('#metric-block').textContent = result.block_number;
      document.querySelector('#metric-age').textContent = `Scan ${result.elapsed_ms} ms · ${result.pools} pools`;
      render();
      setMessage(`Scan complete at block ${result.block_number}. ${result.cleared} of ${result.candidates} candidates cleared the floor.`);
      await refreshStatus();
    } catch (error) {
      setMessage(error.message, true);
    } finally {
      scanButton.disabled = false;
    }
  }

  async function connectWallet() {
    if (window.ethereum) {
      const accounts = await window.ethereum.request({method: 'eth_requestAccounts'});
      account = accounts[0];
      const chainId = await window.ethereum.request({method: 'eth_chainId'});
      if (parseInt(chainId, 16) !== status.chain_id) {
        await window.ethereum.request({
          method: 'wallet_switchEthereumChain',
          params: [{chainId: '0x' + status.chain_id.toString(16)}],
        }).catch(async () => {
          await window.ethereum.request({
            method: 'wallet_addEthereumChain',
            params: [{
              chainId: '0x' + status.chain_id.toString(16),
              chainName: 'Anvil BNB fork',
              rpcUrls: ['http://127.0.0.1:8545'],
              nativeCurrency: {name: 'BNB', symbol: 'BNB', decimals: 18},
            }],
          });
        });
      }
    } else if (status && status.fork && status.demo_account) {
      account = status.demo_account;
      setMessage('No injected wallet found. Using the local fork demo account; the app still never sees a private key.');
    } else {
      throw new Error('Install MetaMask or Rabby, or open this page against the local fork.');
    }
    await refreshStatus();
    return account;
  }

  async function sendTx(tx) {
    if (window.ethereum && account && account.toLowerCase() !== (status.demo_account || '').toLowerCase()) {
      return window.ethereum.request({method: 'eth_sendTransaction', params: [tx]});
    }
    const response = await fetch('/api/bnb/fork-send', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(tx),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Fork send failed');
    return result.hash;
  }

  async function approve(routeId) {
    try {
      setMessage('Re-simulating at the latest block…');
      const simResponse = await fetch('/api/bnb/resimulate', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          route_id: routeId,
          min_profit_usd: Number(document.querySelector('#min-profit').value),
        }),
      });
      const sim = await simResponse.json();
      if (!simResponse.ok) throw new Error(sim.error || 'Re-simulation failed');
      if (!sim.ok) throw new Error(sim.reason || 'Route no longer clears the floor.');
      const wallet = account || await connectWallet();
      const buildResponse = await fetch('/api/bnb/build', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({route_id: routeId, account: wallet, use_flash: false}),
      });
      const built = await buildResponse.json();
      if (!buildResponse.ok) throw new Error(built.error || 'Could not build the transaction');
      if (built.approve) {
        setMessage('Confirm the token approval in your wallet…');
        const approveHash = await sendTx(built.approve);
        setMessage(`Approval sent ${approveHash}. Confirm the arbitrage transaction…`);
      } else {
        setMessage('Confirm the arbitrage transaction in your wallet…');
      }
      const hash = await sendTx(built.execute);
      setMessage(`Signed and submitted ${hash}. The executor keeps the profit only if minProfit is met.`);
    } catch (error) {
      setMessage(error.message, true);
    }
  }

  scanButton.addEventListener('click', scan);
  list.addEventListener('click', event => {
    const button = event.target.closest('[data-approve]');
    if (button) approve(button.dataset.approve);
  });
  setInterval(() => { if (routes.length) render(); }, 250);
  refreshStatus().catch(error => setMessage(error.message, true));
}

if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', startBnbPage);
if (typeof module !== 'undefined') module.exports = {dollars, short};
