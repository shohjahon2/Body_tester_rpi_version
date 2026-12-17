import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import '../styles/pages/_admin.scss';
import OnScreenKeyboard from '../components/OnScreenKeyboard';

// Yashirin admin panel. Kirish: logotipga 5 marta bosish (Header.jsx).
// Parol backend'da lokal tekshiriladi (backend/admin_auth.py).
const API = 'http://localhost:8000';
const IDLE_MS = 2 * 60 * 1000; // 2 daqiqa harakatsiz -> chiqib ketadi

const ACTIONS = [
  { key: 'tare', label: 'Tarozini nolga keltirish', hint: 'Tarozi bo\'sh bo\'lishi kerak', confirm: true },
  { key: 'exit-kiosk', label: 'Kiosk\'dan chiqish (terminal)', hint: 'Qaytish: ish stolidagi "Bodytester" yorlig\'i', confirm: true },
  { key: 'restart-app', label: 'Dasturni qayta ishga tushirish', confirm: true },
  { key: 'reboot', label: 'Pi\'ni qayta yoqish', confirm: true, danger: true },
  { key: 'shutdown', label: 'Pi\'ni o\'chirish', confirm: true, danger: true },
];

const Admin = () => {
  const navigate = useNavigate();
  const [token, setToken] = useState(null);
  const [pin, setPin] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [status, setStatus] = useState(null);
  const [pending, setPending] = useState(null); // tasdiq kutayotgan amal
  const [busy, setBusy] = useState(false);
  const [pinForm, setPinForm] = useState({ old_pin: '', new_pin: '', repeat: '' });
  const [kbField, setKbField] = useState(null); // parol o'zgartirishda klaviatura qaysi maydonga yozadi
  const idleRef = useRef(null);

  const leave = useCallback(() => {
    if (token) {
      fetch(`${API}/admin/logout`, { method: 'POST', headers: { 'X-Admin-Token': token } }).catch(() => {});
    }
    navigate('/');
  }, [token, navigate]);

  // Harakatsizlik taymeri
  useEffect(() => {
    const reset = () => {
      clearTimeout(idleRef.current);
      idleRef.current = setTimeout(leave, IDLE_MS);
    };
    reset();
    window.addEventListener('pointerdown', reset);
    window.addEventListener('keydown', reset);
    return () => {
      clearTimeout(idleRef.current);
      window.removeEventListener('pointerdown', reset);
      window.removeEventListener('keydown', reset);
    };
  }, [leave]);

  const call = useCallback(async (path, { method = 'POST', body } = {}) => {
    const res = await fetch(`${API}${path}`, {
      method,
      headers: { 'Content-Type': 'application/json', ...(token ? { 'X-Admin-Token': token } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 && token) {
      setToken(null);
      setStatus(null);
    }
    if (!res.ok) throw new Error(data.detail || `Xato ${res.status}`);
    return data;
  }, [token]);

  const loadStatus = useCallback(() => {
    call('/admin/status', { method: 'GET' }).then(setStatus).catch((e) => setError(e.message));
  }, [call]);

  useEffect(() => {
    if (!token) return undefined;
    loadStatus();
    const t = setInterval(loadStatus, 5000);
    return () => clearInterval(t);
  }, [token, loadStatus]);

  const login = async (e) => {
    e?.preventDefault();
    if (!pin || busy) return;
    setError('');
    setBusy(true);
    try {
      const data = await call('/admin/login', { body: { pin } });
      setToken(data.token);
      setPin('');
    } catch (err) {
      setError(err.message);
      setPin('');
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (action) => {
    if (action.confirm && pending !== action.key) {
      setPending(action.key);
      setMessage('');
      return;
    }
    setPending(null);
    setError('');
    setBusy(true);
    try {
      const data = await call(`/admin/${action.key}`);
      if (action.key === 'tare') setMessage(`Tarozi nolga keltirildi (offset ${data.offset})`);
      else if (action.key === 'restart-app') {
        setMessage('Dastur qayta ishga tushirilmoqda...');
        setTimeout(() => window.location.assign('/'), 15000);
      } else if (action.key === 'exit-kiosk') setMessage('Kiosk yopilmoqda...');
      else setMessage(action.key === 'reboot' ? 'Pi qayta yoqilmoqda...' : 'Pi o\'chirilmoqda...');
      loadStatus();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const changePin = async (e) => {
    e?.preventDefault();
    setKbField(null);
    setError('');
    setMessage('');
    if (pinForm.new_pin !== pinForm.repeat) {
      setError('Yangi parollar bir xil emas');
      return;
    }
    try {
      await call('/admin/change-pin', { body: { old_pin: pinForm.old_pin, new_pin: pinForm.new_pin } });
      setPinForm({ old_pin: '', new_pin: '', repeat: '' });
      setToken(null);
      setStatus(null);
      setMessage('Parol o\'zgartirildi. Yangi parol bilan qayta kiring.');
    } catch (err) {
      setError(err.message);
    }
  };

  if (!token) {
    return (
      <div className="admin">
        <form className="admin__card admin__card--login" onSubmit={login}>
          <div className="admin__row admin__row--between">
            <h2 className="admin__title">Admin</h2>
            <button type="button" className="admin__button admin__button--ghost" onClick={leave}>Orqaga</button>
          </div>
          <input
            className="admin__input"
            type="password"
            inputMode="none"
            autoFocus
            autoComplete="new-password"
            placeholder="Parol"
            value={pin}
            onChange={(e) => setPin(e.target.value)}
          />
          {error && <p className="admin__error">{error}</p>}
          {message && <p className="admin__message">{message}</p>}
          <OnScreenKeyboard value={pin} onChange={setPin} onEnter={login} enterLabel="Kirish" />
        </form>
      </div>
    );
  }

  const yesNo = (v) => (v === null || v === undefined ? '—' : v ? 'bor' : 'yo\'q');
  const power = status?.throttled && status.throttled !== '0x0' ? `muammo (${status.throttled})` : 'normal';

  return (
    <div className="admin">
      <div className="admin__card">
        <div className="admin__row admin__row--between">
          <h2 className="admin__title">Admin panel</h2>
          <button type="button" className="admin__button admin__button--ghost" onClick={leave}>Chiqish</button>
        </div>

        {status && (
          <div className="admin__status">
            <div><span>Qurilma</span><b>{status.serial || '—'}</b></div>
            <div><span>Server bilan aloqa</span><b>{yesNo(status.server_ok)}</b></div>
            <div><span>Yuborilmagan o'lchovlar</span><b>{status.measurements_pending}</b></div>
            <div><span>Yuborilmagan rasmlar</span><b>{status.photos_pending}</b></div>
            <div><span>Keshdagi yuzlar</span><b>{status.faces_cached}</b></div>
            <div><span>Tarozi hozir</span><b>{status.weight_kg ?? '—'} kg</b></div>
            <div><span>Elektr ta'minoti</span><b>{power}</b></div>
            <div><span>IP</span><b>{(status.ip || []).join(', ') || '—'}</b></div>
          </div>
        )}

        {error && <p className="admin__error">{error}</p>}
        {message && <p className="admin__message">{message}</p>}

        <div className="admin__actions">
          {ACTIONS.map((a) => (
            <button
              key={a.key}
              type="button"
              disabled={busy}
              className={`admin__button ${a.danger ? 'admin__button--danger' : ''} ${pending === a.key ? 'admin__button--confirm' : ''}`}
              onClick={() => runAction(a)}
            >
              {pending === a.key ? 'Tasdiqlash uchun yana bosing' : a.label}
              {a.hint && pending !== a.key && <small>{a.hint}</small>}
            </button>
          ))}
        </div>

        <form className="admin__pin-form" onSubmit={changePin}>
          <p className="admin__subtitle">Parolni o'zgartirish</p>
          <input className={`admin__input ${kbField === 'old_pin' ? 'admin__input--active' : ''}`} type="password" inputMode="none"
            autoComplete="new-password" placeholder="Eski parol" onFocus={() => setKbField('old_pin')}
            value={pinForm.old_pin} onChange={(e) => setPinForm({ ...pinForm, old_pin: e.target.value })} />
          <input className={`admin__input ${kbField === 'new_pin' ? 'admin__input--active' : ''}`} type="password" inputMode="none"
            autoComplete="new-password" placeholder="Yangi parol (kamida 4 belgi)" onFocus={() => setKbField('new_pin')}
            value={pinForm.new_pin} onChange={(e) => setPinForm({ ...pinForm, new_pin: e.target.value })} />
          <input className={`admin__input ${kbField === 'repeat' ? 'admin__input--active' : ''}`} type="password" inputMode="none"
            autoComplete="new-password" placeholder="Yangi parol (yana)" onFocus={() => setKbField('repeat')}
            value={pinForm.repeat} onChange={(e) => setPinForm({ ...pinForm, repeat: e.target.value })} />
          <button type="submit" className="admin__button"
            disabled={!pinForm.old_pin || !pinForm.new_pin || !pinForm.repeat}>Saqlash</button>
        </form>
        {kbField && (
          <div ref={(el) => el?.scrollIntoView({ block: 'end' })}>
            <OnScreenKeyboard
              value={pinForm[kbField]}
              onChange={(v) => setPinForm((f) => ({ ...f, [kbField]: v }))}
              onEnter={() => {
                const order = ['old_pin', 'new_pin', 'repeat'];
                const next = order[order.indexOf(kbField) + 1];
                if (next) setKbField(next); else changePin();
              }}
              enterLabel={kbField === 'repeat' ? 'Saqlash' : 'Keyingi'}
              onClose={() => setKbField(null)}
            />
          </div>
        )}
      </div>
    </div>
  );
};

export default Admin;
