// Modbus Master/Slave Web Application

let pollingActive = false;
let pollingConfigs = [];
let panelRefreshIntervals = {};

// ========== INITIALIZATION ==========

document.addEventListener('DOMContentLoaded', function() {
    loadPorts();
    updateStatus();
    setInterval(updateStatus, 2000);
    updatePanelModeFields();
});

// ========== UTILITY FUNCTIONS ==========

function showTab(tabName) {
    // Hide all tabs
    const tabContents = document.querySelectorAll('.tab-content');
    tabContents.forEach(tab => tab.classList.remove('active'));
    
    // Remove active from all buttons
    const tabBtns = document.querySelectorAll('.tab-btn');
    tabBtns.forEach(btn => btn.classList.remove('active'));
    
    // Show selected tab
    const selectedTab = document.getElementById(tabName);
    if (selectedTab) {
        selectedTab.classList.add('active');
    }
    
    // Mark button as active
    event.target.classList.add('active');
    
    // Refresh panels if switching to panels tab
    if (tabName === 'panels') {
        refreshPanels();
    }
    if (tabName === 'plcsim') {
        plcsimEnter();
    } else {
        plcsimLeave();
    }
}

function showAlert(message, type = 'info') {
    const alertBox = document.createElement('div');
    alertBox.className = `alert alert-${type}`;
    alertBox.textContent = message;
    
    const container = document.querySelector('.container');
    container.insertBefore(alertBox, container.firstChild);
    
    setTimeout(() => alertBox.remove(), 5000);
}

function updateStatus() {
    fetch('/api/status')
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                const status = data.status;
                const indicator = document.getElementById('statusIndicator');
                const statusText = document.getElementById('statusText');
                const modeText = document.getElementById('modeText');
                
                indicator.classList.remove('disconnected', 'connected', 'slave');
                
                if (status.is_slave) {
                    indicator.classList.add('slave');
                    statusText.textContent = 'Slave Activo';
                    modeText.textContent = `🟢 ID: ${status.config.slave_id || 'N/A'}`;
                } else if (status.is_connected) {
                    indicator.classList.add('connected');
                    statusText.textContent = 'Conectado (Master)';
                    modeText.textContent = `🔴 ${status.config.port || 'N/A'}`;
                } else {
                    indicator.classList.add('disconnected');
                    statusText.textContent = 'Desconectado';
                    modeText.textContent = '';
                }
            }
        })
        .catch(err => console.error('Error actualizando estado:', err));
}

function loadPorts() {
    fetch('/api/ports')
        .then(r => r.json())
        .then(data => {
            if (data.success && data.ports) {
                const masterPort = document.getElementById('masterPort');
                const slavePort = document.getElementById('slavePort');
                
                [masterPort, slavePort].forEach(select => {
                    const currentValue = select.value;
                    select.innerHTML = '<option value="">-- Seleccionar puerto --</option>';
                    
                    data.ports.forEach(port => {
                        const option = document.createElement('option');
                        option.value = port.port;
                        option.textContent = `${port.port} - ${port.description}`;
                        select.appendChild(option);
                    });
                    
                    if (currentValue) {
                        select.value = currentValue;
                    }
                });
            }
        })
        .catch(err => console.error('Error cargando puertos:', err));
}

function displayResult(elementId, data, isError = false) {
    const element = document.getElementById(elementId);
    element.classList.toggle('error', isError);
    element.classList.toggle('success', !isError);
    
    if (typeof data === 'string') {
        element.textContent = data;
    } else {
        element.textContent = JSON.stringify(data, null, 2);
    }
}

// ========== MASTER FUNCTIONS ==========

function masterConnect() {
    const config = {
        port: document.getElementById('masterPort').value,
        baudrate: document.getElementById('masterBaudrate').value,
        mode: document.getElementById('masterMode').value,
        parity: document.getElementById('masterParity').value,
        stopbits: document.getElementById('masterStopbits').value,
        bytesize: document.getElementById('masterBytesize').value,
        timeout: document.getElementById('masterTimeout').value
    };
    
    if (!config.port) {
        showAlert('Por favor selecciona un puerto', 'error');
        return;
    }
    
    fetch('/api/master/connect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showAlert(data.message, 'success');
            updateStatus();
        } else {
            showAlert(data.error || data.message, 'error');
        }
    })
    .catch(err => {
        console.error('Error:', err);
        showAlert('Error de conexión: ' + err, 'error');
    });
}

function masterDisconnect() {
    fetch('/api/master/disconnect', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            showAlert(data.message, data.success ? 'success' : 'error');
            updateStatus();
        })
        .catch(err => showAlert('Error: ' + err, 'error'));
}

function masterRead() {
    const config = {
        slave_id: document.getElementById('readSlaveId').value,
        type: document.getElementById('readRegType').value,
        address: document.getElementById('readAddress').value,
        count: document.getElementById('readCount').value
    };
    
    fetch('/api/master/read', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            displayResult('readResult', {
                Tipo: config.type,
                'ID Slave': config.slave_id,
                Dirección: config.address,
                Cantidad: config.count,
                Datos: data.data,
                Timestamp: data.timestamp
            });
        } else {
            displayResult('readResult', data.error, true);
        }
    })
    .catch(err => displayResult('readResult', 'Error: ' + err, true));
}

function masterWrite() {
    const config = {
        slave_id: document.getElementById('writeSlaveId').value,
        type: document.getElementById('writeRegType').value,
        address: document.getElementById('writeAddress').value,
        value: document.getElementById('writeValue').value
    };
    
    if (config.type === 'Coil') {
        config.value = config.value.toLowerCase() === 'true' || config.value === '1';
    } else {
        config.value = parseInt(config.value);
    }
    
    fetch('/api/master/write', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    })
    .then(r => r.json())
    .then(data => {
        showAlert(data.message, data.success ? 'success' : 'error');
    })
    .catch(err => showAlert('Error: ' + err, 'error'));
}

function updateWriteValueInput() {
    const regType = document.getElementById('writeRegType').value;
    const valueInput = document.getElementById('writeValue');
    
    if (regType === 'Coil') {
        valueInput.placeholder = 'true/false o 1/0';
        valueInput.value = 'false';
    } else {
        valueInput.placeholder = '0-65535';
        valueInput.value = '0';
    }
}

function addPollingConfig() {
    const config = {
        id: 'polling_' + Date.now(),
        slave_id: 1,
        type: 'Holding Register',
        address: 0,
        count: 1
    };
    
    pollingConfigs.push(config);
    renderPollingConfigs();
}

function renderPollingConfigs() {
    const container = document.getElementById('pollingConfig');
    container.innerHTML = '';
    
    pollingConfigs.forEach((config, index) => {
        const div = document.createElement('div');
        div.className = 'card';
        div.style.marginBottom = '10px';
        div.innerHTML = `
            <div class="form-row">
                <div class="form-group">
                    <label>ID Slave</label>
                    <input type="number" value="${config.slave_id}" min="1" max="247"
                           onchange="pollingConfigs[${index}].slave_id = parseInt(this.value)">
                </div>
                <div class="form-group">
                    <label>Tipo</label>
                    <select onchange="pollingConfigs[${index}].type = this.value">
                        <option value="Coil" ${config.type === 'Coil' ? 'selected' : ''}>Bobina</option>
                        <option value="Discrete Input" ${config.type === 'Discrete Input' ? 'selected' : ''}>Entrada Discreta</option>
                        <option value="Holding Register" ${config.type === 'Holding Register' ? 'selected' : ''}>Registro de Tenencia</option>
                        <option value="Input Register" ${config.type === 'Input Register' ? 'selected' : ''}>Registro de Entrada</option>
                    </select>
                </div>
                <div class="form-group">
                    <label>Dirección</label>
                    <input type="number" value="${config.address}" min="0"
                           onchange="pollingConfigs[${index}].address = parseInt(this.value)">
                </div>
                <div class="form-group">
                    <label>Cantidad</label>
                    <input type="number" value="${config.count}" min="1"
                           onchange="pollingConfigs[${index}].count = parseInt(this.value)">
                </div>
                <button type="button" onclick="removePollingConfig(${index})" class="btn-danger" style="align-self: flex-end;">❌ Remover</button>
            </div>
        `;
        container.appendChild(div);
    });
}

function removePollingConfig(index) {
    pollingConfigs.splice(index, 1);
    renderPollingConfigs();
}

function startPolling() {
    if (pollingConfigs.length === 0) {
        showAlert('Agrega al menos una configuración de lectura', 'warning');
        return;
    }
    
    const config = {
        config: pollingConfigs,
        interval: parseFloat(document.getElementById('pollingIntervalValue').value)
    };
    
    fetch('/api/master/polling/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showAlert(data.message, 'success');
            pollingActive = true;
            updatePollingReadings();
            setInterval(updatePollingReadings, 1000);
        } else {
            showAlert(data.error, 'error');
        }
    })
    .catch(err => showAlert('Error: ' + err, 'error'));
}

function stopPolling() {
    fetch('/api/master/polling/stop', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            showAlert(data.message, data.success ? 'success' : 'error');
            pollingActive = false;
        })
        .catch(err => showAlert('Error: ' + err, 'error'));
}

function updatePollingReadings() {
    if (!pollingActive) return;
    
    fetch('/api/master/readings')
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                const readings = data.readings;
                let html = '<table class="data-table"><tr><th>Clave</th><th>Valor</th><th>Estado</th><th>Timestamp</th></tr>';
                
                for (const [key, value] of Object.entries(readings)) {
                    if (key === 'timestamp') continue;
                    
                    const row = value;
                    const valueStr = Array.isArray(row.value) ? row.value.join(', ') : row.value;
                    html += `<tr>
                        <td>${key}</td>
                        <td>${valueStr}</td>
                        <td><span style="color: ${row.status === 'OK' ? 'green' : 'red'}">${row.status}</span></td>
                        <td>${new Date(row.timestamp * 1000).toLocaleTimeString()}</td>
                    </tr>`;
                }
                
                html += '</table>';
                document.getElementById('pollingReadings').innerHTML = html;
            }
        })
        .catch(err => console.error('Error actualizando lecturas:', err));
}

function clearReadings() {
    // Limpiar lectura en servidor (opcional)
    showAlert('Lecturas limpiadas', 'success');
    document.getElementById('pollingReadings').innerHTML = '';
}

// ========== SLAVE FUNCTIONS ==========

function slaveStart() {
    const config = {
        port: document.getElementById('slavePort').value,
        baudrate: document.getElementById('slaveBaudrate').value,
        slave_id: document.getElementById('slaveId').value,
        mode: document.getElementById('slaveMode').value,
        parity: document.getElementById('slaveParity').value,
        stopbits: document.getElementById('slaveStopbits').value,
        bytesize: document.getElementById('slaveBytesize').value,
        timeout: document.getElementById('slaveTimeout').value
    };
    
    if (!config.port) {
        showAlert('Por favor selecciona un puerto', 'error');
        return;
    }
    
    fetch('/api/slave/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showAlert(data.message, 'success');
            updateStatus();
            refreshSlaveRegisters();
            // Actualizar cada 500ms
            setInterval(refreshSlaveRegisters, 500);
        } else {
            showAlert(data.error || data.message, 'error');
        }
    })
    .catch(err => showAlert('Error: ' + err, 'error'));
}

function slaveStop() {
    fetch('/api/slave/stop', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            showAlert(data.message, data.success ? 'success' : 'error');
            updateStatus();
        })
        .catch(err => showAlert('Error: ' + err, 'error'));
}

function refreshSlaveRegisters() {
    fetch('/api/slave/registers')
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                const registers = data.registers;
                let html = '<div style="display: grid; grid-template-columns: repeat(2, 1fr); gap: 15px;">';
                
                for (const [category, regs] of Object.entries(registers)) {
                    html += `<div class="card">
                        <h3 style="color: #667eea;">${category}</h3>
                        <div style="max-height: 200px; overflow-y: auto; font-family: monospace; font-size: 0.85em;">`;
                    
                    for (const [addr, value] of Object.entries(regs).slice(0, 20)) {
                        html += `<div>[${addr}]: ${value}</div>`;
                    }
                    
                    if (Object.keys(regs).length > 20) {
                        html += `<div style="color: #999;">... y ${Object.keys(regs).length - 20} más</div>`;
                    }
                    
                    html += '</div></div>';
                }
                
                html += '</div>';
                document.getElementById('slaveRegistersDisplay').innerHTML = html;
            }
        })
        .catch(err => console.error('Error refrescando registros:', err));
}

function setSalveRegister() {
    const config = {
        type: document.getElementById('editRegType').value,
        address: parseInt(document.getElementById('editAddress').value),
        value: document.getElementById('editValue').value
    };
    
    // Convertir valor según tipo
    if (config.type.includes('coil') || config.type.includes('discrete')) {
        config.value = config.value.toLowerCase() === 'true' || config.value === '1';
    } else {
        config.value = parseInt(config.value);
    }
    
    fetch('/api/slave/register/set', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    })
    .then(r => r.json())
    .then(data => {
        showAlert(data.message, data.success ? 'success' : 'error');
        if (data.success) {
            refreshSlaveRegisters();
        }
    })
    .catch(err => showAlert('Error: ' + err, 'error'));
}

// ========== PANEL FUNCTIONS ==========

function updatePanelModeFields() {
    const mode = document.getElementById('panelMode').value;
    const slaveIdField = document.getElementById('panelSlaveIdField');
    
    if (mode === 'slave') {
        slaveIdField.style.display = 'none';
    } else {
        slaveIdField.style.display = 'flex';
    }
}

function createPanel() {
    const panel = {
        name: document.getElementById('panelName').value,
        mode: document.getElementById('panelMode').value,
        slave_id: document.getElementById('panelSlaveId').value,
        register_type: document.getElementById('panelRegType').value,
        address: document.getElementById('panelAddress').value,
        count: document.getElementById('panelCount').value,
        refresh_interval: document.getElementById('panelRefreshInterval').value
    };
    
    fetch('/api/panels/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(panel)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showAlert('Panel creado', 'success');
            refreshPanels();
            document.getElementById('createPanelForm').reset();
        } else {
            showAlert(data.error, 'error');
        }
    })
    .catch(err => showAlert('Error: ' + err, 'error'));
}

function refreshPanels() {
    fetch('/api/panels')
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                const container = document.getElementById('panelsContainer');
                container.innerHTML = '';
                
                data.panels.forEach(panel => {
                    renderPanel(panel);
                });
            }
        })
        .catch(err => console.error('Error:', err));
}

function renderPanel(panel) {
    const container = document.getElementById('panelsContainer');
    const panelDiv = document.createElement('div');
    panelDiv.className = 'panel-item';
    panelDiv.id = 'panel_' + panel.id;
    
    panelDiv.innerHTML = `
        <h3>
            ${panel.name}
            <span style="font-size: 0.8em; color: #999;">${panel.mode.toUpperCase()}</span>
        </h3>
        <div class="panel-controls">
            <button onclick="deletePanelItem('${panel.id}')" class="btn-danger">🗑️</button>
        </div>
        <div style="font-size: 0.9em; color: #666; margin-bottom: 10px;">
            <div>Tipo: ${panel.register_type}</div>
            <div>Dirección: ${panel.address} (Cantidad: ${panel.count})</div>
            ${panel.mode === 'master' ? `<div>ID Slave: ${panel.slave_id}</div>` : ''}
        </div>
        <div class="panel-data">
            <div class="panel-value" id="panel_data_${panel.id}">Cargando...</div>
        </div>
    `;
    
    container.appendChild(panelDiv);
    
    // Actualizar datos del panel
    updatePanelData(panel);
    
    // Actualizar cada intervalo especificado
    const interval = setInterval(() => {
        updatePanelData(panel);
    }, panel.refresh_interval);
    
    panelRefreshIntervals[panel.id] = interval;
}

function updatePanelData(panel) {
    fetch('/api/panels/' + panel.id)
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                const dataElement = document.getElementById('panel_data_' + panel.id);
                const value = data.data;
                
                if (Array.isArray(value)) {
                    dataElement.textContent = value.join(', ');
                } else {
                    dataElement.textContent = value !== null ? value : 'N/A';
                }
            }
        })
        .catch(err => console.error('Error:', err));
}

function deletePanelItem(panelId) {
    if (!confirm('¿Eliminar este panel?')) return;

    fetch('/api/panels/' + panelId, { method: 'DELETE' })
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                showAlert('Panel eliminado', 'success');
                clearInterval(panelRefreshIntervals[panelId]);
                delete panelRefreshIntervals[panelId];
                document.getElementById('panel_' + panelId).remove();
            } else {
                showAlert(data.error, 'error');
            }
        })
        .catch(err => showAlert('Error: ' + err, 'error'));
}

// ========== PLC-SIM (LOGO! 9) ==========

let plcsimTimer = null;
let plcsimCfg = null;

function plcsimEnter() {
    fetch('/api/plcsim/config')
        .then(r => r.json())
        .then(data => {
            if (!data.success) return;
            plcsimCfg = data.config;
            const s = plcsimCfg.server, g = plcsimCfg.gateway;
            setVal('psSrvHost', s.host); setVal('psSrvPort', s.port); setVal('psSrvUnit', s.unit_id);
            setVal('psGwHost', g.host); setVal('psGwPort', g.port); setVal('psGwUnit', g.unit_id);
            setVal('psGwPoll', g.poll_ms); setVal('psGwTimeout', g.timeout_s);
            renderScaleForms();
        });
    plcsimRefresh();
    if (plcsimTimer) clearInterval(plcsimTimer);
    plcsimTimer = setInterval(plcsimRefresh, 1000);
}

function plcsimLeave() {
    if (plcsimTimer) { clearInterval(plcsimTimer); plcsimTimer = null; }
}

function setVal(id, v) { const el = document.getElementById(id); if (el) el.value = v; }

function plcsimStart() {
    fetch('/api/plcsim/start', { method: 'POST' })
        .then(r => r.json())
        .then(d => { showAlert(d.message || d.error, d.success ? 'success' : 'error'); plcsimRefresh(); });
}

function plcsimStop() {
    fetch('/api/plcsim/stop', { method: 'POST' })
        .then(r => r.json())
        .then(d => { showAlert(d.message, 'success'); plcsimRefresh(); });
}

function plcsimSaveConfig() {
    const patch = {
        server: {
            host: document.getElementById('psSrvHost').value,
            port: parseInt(document.getElementById('psSrvPort').value),
            unit_id: parseInt(document.getElementById('psSrvUnit').value)
        },
        gateway: {
            host: document.getElementById('psGwHost').value,
            port: parseInt(document.getElementById('psGwPort').value),
            unit_id: parseInt(document.getElementById('psGwUnit').value),
            poll_ms: parseInt(document.getElementById('psGwPoll').value),
            timeout_s: parseFloat(document.getElementById('psGwTimeout').value)
        }
    };
    fetch('/api/plcsim/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch)
    })
    .then(r => r.json())
    .then(d => {
        if (!d.success) { showAlert(d.error || 'error', 'error'); return; }
        plcsimCfg = d.config;
        showAlert(d.restart_required
            ? 'Guardado. Reinicia el simulador para aplicar host/puerto del servidor.'
            : 'Configuración guardada', d.restart_required ? 'warning' : 'success');
    });
}

function plcsimCmd(station, action, value) {
    fetch('/api/plcsim/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ station, action, value })
    })
    .then(r => r.json())
    .then(d => showAlert(d.message || d.error, d.success ? 'success' : 'error'));
}

function plcsimRefresh() {
    fetch('/api/plcsim/status')
        .then(r => r.json())
        .then(data => {
            if (!data.success) return;
            const st = data.status;
            const line = document.getElementById('plcsimStatusLine');
            if (st.server_error) {
                line.className = 'result-box error';
                line.textContent = 'ERROR: ' + st.server_error;
            } else if (st.running) {
                line.className = 'result-box success';
                line.textContent =
                    `Corriendo · servidor ${st.server_listen} · gateway ${st.gateway_target} `
                    + `[${st.gateway_connected ? 'conectado' : 'sin conexión'}] · `
                    + `heartbeat ${st.heartbeat} · uptime ${st.uptime_s}s · origen SIM (IR2007=0)`;
            } else {
                line.className = 'result-box';
                line.textContent = 'Detenido';
            }
            renderPlcsimStations(st.stations || []);
        })
        .catch(() => {});
}

function renderPlcsimStations(stations) {
    const box = document.getElementById('plcsimStations');
    if (!stations.length) { box.innerHTML = ''; return; }
    box.innerHTML = stations.map((s, i) => {
        const alarms = s.alarms_text.length
            ? s.alarms_text.map(a => `<span class="ps-alarm">${a}</span>`).join(' ')
            : '<span style="color:#2e7d32;">sin alarmas</span>';
        return `
        <div class="card">
            <h3>${s.name} <span style="font-size:0.7em;color:#999;">nodo LoRa slot ${s.node_slot}</span></h3>
            <table class="data-table">
                <tr><th>Nivel</th><th>Caudal</th><th>Acum. día</th><th>Acum. mes</th>
                    <th>Enlace</th><th>RSSI</th><th>Edad</th><th>Err lect.</th></tr>
                <tr>
                    <td>${(s.level_x100/100).toFixed(2)} <small>(crudo ${s.level_raw})</small></td>
                    <td>${(s.flow_x100/100).toFixed(2)} <small>(crudo ${s.flow_raw})</small></td>
                    <td>${s.day_m3.toFixed(3)} m³</td>
                    <td>${s.month_m3.toFixed(3)} m³</td>
                    <td>${s.link ? '🟢' : '🔴'}</td>
                    <td>${s.rssi} dBm</td>
                    <td>${s.age_s} s</td>
                    <td>${s.read_errors}</td>
                </tr>
            </table>
            <div style="margin:8px 0;">Alarmas (hb+9): ${alarms}</div>
            <div style="margin:8px 0;">Sirena:
                <strong>${s.siren_on ? 'ACTIVA' : 'apagada'}</strong>
                · modo ${s.siren_auto ? 'AUTO' : 'MANUAL'}
                ${s.silenced ? '· <em>silenciada</em>' : ''}
            </div>
            <div class="button-group">
                <button type="button" class="btn-warning" onclick="plcsimCmd(${i},'silence',true)">Silenciar</button>
                <button type="button" class="btn-primary" onclick="plcsimCmd(${i},'siren_auto',${s.siren_auto ? 'false' : 'true'})">
                    ${s.siren_auto ? 'Pasar a MANUAL' : 'Pasar a AUTO'}</button>
                <button type="button" class="btn-primary" onclick="plcsimCmd(${i},'siren_manual',true)">Sirena ON (manual)</button>
                <button type="button" class="btn-danger" onclick="plcsimCmd(${i},'siren_manual',false)">Sirena OFF (manual)</button>
                <button type="button" class="btn-warning" onclick="plcsimCmd(${i},'reset_day',true)">Reset acum. día</button>
                <button type="button" class="btn-warning" onclick="plcsimCmd(${i},'reset_month',true)">Reset acum. mes</button>
            </div>
        </div>`;
    }).join('');
}

function renderScaleForms() {
    const box = document.getElementById('plcsimScaleForms');
    if (!plcsimCfg || !plcsimCfg.stations) { box.innerHTML = ''; return; }
    const units = {
        level: ['%', 'm', 'cm', 'mca'],
        flow: ['L/s', 'm³/h', 'L/min', 'GPM']
    };
    box.innerHTML = plcsimCfg.stations.map((stn, i) => {
        const row = (v, key, sc) => `
            <div class="form-row">
                <div class="form-group"><label>${v} raw_min</label>
                    <input type="number" id="ps_${i}_${key}_rmin" value="${sc.raw_min}"></div>
                <div class="form-group"><label>${v} raw_max</label>
                    <input type="number" id="ps_${i}_${key}_rmax" value="${sc.raw_max}"></div>
                <div class="form-group"><label>${v} eng_min ×100</label>
                    <input type="number" id="ps_${i}_${key}_emin" value="${sc.eng_min}"></div>
                <div class="form-group"><label>${v} eng_max ×100</label>
                    <input type="number" id="ps_${i}_${key}_emax" value="${sc.eng_max}"></div>
                <div class="form-group"><label>${v} unidad</label>
                    <select id="ps_${i}_${key}_unit">${units[key].map((u, ui) =>
                        `<option value="${ui}" ${ui === (sc.unit || 0) ? 'selected' : ''}>${u}</option>`).join('')}</select></div>
                <div class="form-group"><label>${v} filtro</label>
                    <input type="number" id="ps_${i}_${key}_filt" value="${sc.filter || 0}" min="0" max="100"></div>
            </div>`;
        return `
        <div class="card" style="margin-bottom:10px;">
            <h3>${stn.name}</h3>
            ${row('Nivel', 'level', stn.scale.level)}
            ${row('Caudal', 'flow', stn.scale.flow)}
            <div class="button-group">
                <button type="button" class="btn-primary" onclick="plcsimApplyScale(${i})">Aplicar escala (cb+8)</button>
            </div>
        </div>`;
    }).join('');
}

function plcsimApplyScale(i) {
    const g = (k) => document.getElementById('ps_' + i + '_' + k);
    const pick = (key) => ({
        raw_min: parseInt(g(key + '_rmin').value),
        raw_max: parseInt(g(key + '_rmax').value),
        eng_min: parseInt(g(key + '_emin').value),
        eng_max: parseInt(g(key + '_emax').value),
        unit: parseInt(g(key + '_unit').value),
        filter: parseInt(g(key + '_filt').value)
    });
    plcsimCmd(i, 'apply_scale', { level: pick('level'), flow: pick('flow') });
    setTimeout(() => fetch('/api/plcsim/config').then(r => r.json()).then(d => {
        if (d.success) { plcsimCfg = d.config; renderScaleForms(); }
    }), 1200);
}
