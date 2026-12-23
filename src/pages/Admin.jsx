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
  const [kbField, setKbField] = useState(null); // klaviatura qaysi maydonga yozadi
  const [device, setDevice] = useState(null);     // joriy seriya / secret (qisqartirilgan)
  const [devForm, setDevForm] = useState({ api_url: '', serial: '', secret: '' });
  const [showSecret, setShowSecret] = useState(false);
  const [devConfirm, setDevConfirm] = useState(false); // "Rostdan ham?" oynasi
  const [sheet, setSheet] = useState(null); // null | 'device' | 'pin' — klaviaturali to'liq ekran oynasi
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
    if (!token) return;
    call('/admin/device-config', { method: 'GET' }).then(setDevice).catch(() => {});
  }, [token, call]);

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
    setError('');
    setMessage('');
    if (pinForm.new_pin !== pinForm.repeat) {
      setError('Yangi parollar bir xil emas');
      return;
    }
    try {
      await call('/admin/change-pin', { body: { old_pin: pinForm.old_pin, new_pin: pinForm.new_pin } });
      setPinForm({ old_pin: '', new_pin: '', repeat: '' });
      closeSheet();
      setToken(null);
      setStatus(null);
      setMessage('Parol o\'zgartirildi. Yangi parol bilan qayta kiring.');
    } catch (err) {
      setError(err.message);
    }
  };

  const openSheet = (name) => {
    setError('');
    setMessage('');
    setSheet(name);
    setKbField(name === 'device' ? 'api_url' : 'old_pin');
  };
  const closeSheet = () => {
    setSheet(null);
    setKbField(null);
  };

  // Qurilma seriyasi/secret — avval "Rostdan ham?" so'raladi
  const askDeviceChange = (e) => {
    e?.preventDefault();
    setError('');
    setMessage('');
    if (!devChanged) {
      setError('Hech bo\'lmasa bitta maydonni to\'ldiring');
      return;
    }
    setDevConfirm(true);
  };

  const saveDevice = async () => {
    setDevConfirm(false);
    setBusy(true);
    setError('');
    setMessage('Server bilan tekshirilmoqda...');
    try {
      await call('/admin/device-config', {
        body: {
          api_url: devForm.api_url.trim() || null,
          serial: devForm.serial.trim() || null,
          secret: devForm.secret.trim() || null,
        },
      });
      setDevForm({ api_url: '', serial: '', secret: '' });
      closeSheet();
      setMessage('Saqlandi. Dastur yangi kalitlar bilan qayta ishga tushmoqda...');
      setTimeout(() => window.location.assign('/'), 15000);
    } catch (err) {
      setMessage('');
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const devChanged = Boolean(devForm.api_url.trim() || devForm.serial.trim() || devForm.secret.trim());
  const newUrl = devForm.api_url.trim().replace(/\/+$/, '');
  const newSerial = devForm.serial.trim();

  const kbValue = kbField in devForm ? devForm[kbField] : pinForm[kbField];
  const kbSet = (v) => (kbField in devForm
    ? setDevForm((f) => ({ ...f, [kbField]: v }))
    : setPinForm((f) => ({ ...f, [kbField]: v })));
  const kbEnter = () => {
    if (kbField === 'api_url') return setKbField('serial');
    if (kbField === 'serial') return setKbField('secret');
    if (kbField === 'secret') return askDeviceChange();
    const order = ['old_pin', 'new_pin', 'repeat'];
    const next = order[order.indexOf(kbField) + 1];
    if (next) setKbField(next); else changePin();
  };
  const kbEnterLabel = { serial: 'Keyingi', secret: 'Almashtirish', repeat: 'Saqlash' }[kbField] || 'Keyingi';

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
          <button type="button" className="admin__button admin__button--ghost" disabled={busy}
            onClick={() => openSheet('device')}>
            Qurilma kalitlari
            <small>Seriya va secret — hozir {device?.serial || '—'}</small>
          </button>
          <button type="button" className="admin__button admin__button--ghost" disabled={busy}
            onClick={() => openSheet('pin')}>
            Parolni o'zgartirish
          </button>
        </div>

      </div>

      {sheet && (
        <div className="admin__sheet">
          <div className="admin__sheet-box">
            <div className="admin__row admin__row--between">
              <h3 className="admin__sheet-title">
                {sheet === 'device' ? 'Qurilma kalitlari' : "Parolni o'zgartirish"}
              </h3>
              <button type="button" className="admin__button admin__button--ghost" onClick={closeSheet}>Bekor qilish</button>
            </div>

            {sheet === 'device' ? (
              <form className="admin__device-form" onSubmit={askDeviceChange}>
                <p className="admin__subtitle">
                  Hozir: server <b>{device?.api_url || '—'}</b> · seriya <b>{device?.serial || '—'}</b> · secret <b>{device?.secret_hint || '—'}</b>
                  <br />Bo'sh qoldirilgan maydon o'zgarmaydi. Endpointlar o'sha-o'sha, faqat server manzili almashadi.
                </p>
                <input className={`admin__input admin__input--url ${kbField === 'api_url' ? 'admin__input--active' : ''}`} type="text" inputMode="none"
                  autoComplete="off" spellCheck={false} placeholder="Yangi server manzili (Base URL), masalan https://server.uz/api"
                  onFocus={() => setKbField('api_url')}
                  value={devForm.api_url} onChange={(e) => setDevForm({ ...devForm, api_url: e.target.value })} />
                <input className={`admin__input ${kbField === 'serial' ? 'admin__input--active' : ''}`} type="text" inputMode="none"
                  autoComplete="off" spellCheck={false} placeholder="Yangi seriya" onFocus={() => setKbField('serial')}
                  value={devForm.serial} onChange={(e) => setDevForm({ ...devForm, serial: e.target.value })} />
                <div className="admin__secret">
                  <input className={`admin__input ${kbField === 'secret' ? 'admin__input--active' : ''}`}
                    type={showSecret ? 'text' : 'password'} inputMode="none" autoComplete="new-password" spellCheck={false}
                    placeholder="Yangi secret (bo'sh — o'zgarmaydi)" onFocus={() => setKbField('secret')}
                    value={devForm.secret} onChange={(e) => setDevForm({ ...devForm, secret: e.target.value })} />
                  <button type="button" className="admin__eye" onPointerDown={(e) => e.preventDefault()}
                    onClick={() => setShowSecret((v) => !v)}>{showSecret ? 'Yashir' : 'Ko\'rsat'}</button>
                </div>
                <button type="submit" className="admin__button" disabled={busy || !devChanged}>Almashtirish</button>
              </form>
            ) : (
              <form className="admin__pin-form" onSubmit={changePin}>
                <input className={`admin__input ${kbField === 'old_pin' ? 'admin__input--active' : ''}`} type="password" inputMode="none"
                  autoComplete="new-password" placeholder="Eski parol" onFocus={() => setKbField('old_pin')}
                  value={pinForm.old_pin} onChange={(e) => setPinForm({ ...pinForm, old_pin: e.target.value })} />
                <input className={`admin__input ${kbField === 'new_pin' ? 'admin__input--active' : ''}`} type="password" inputMode="none"
                  autoComplete="new-password" placeholder="Yangi parol (kamida 4)" onFocus={() => setKbField('new_pin')}
                  value={pinForm.new_pin} onChange={(e) => setPinForm({ ...pinForm, new_pin: e.target.value })} />
                <input className={`admin__input ${kbField === 'repeat' ? 'admin__input--active' : ''}`} type="password" inputMode="none"
                  autoComplete="new-password" placeholder="Yangi parol (yana)" onFocus={() => setKbField('repeat')}
                  value={pinForm.repeat} onChange={(e) => setPinForm({ ...pinForm, repeat: e.target.value })} />
                <button type="submit" className="admin__button"
                  disabled={!pinForm.old_pin || !pinForm.new_pin || !pinForm.repeat}>Saqlash</button>
              </form>
            )}

            {error && <p className="admin__error">{error}</p>}
            {message && <p className="admin__message">{message}</p>}

            {kbField && (
              <OnScreenKeyboard
                value={kbValue}
                onChange={kbSet}
                onEnter={kbEnter}
                enterLabel={kbEnterLabel}
                extraKeys={kbField === 'api_url' ? [':', '/', '_'] : kbField in devForm ? ['_'] : []}
              />
            )}
          </div>
        </div>
      )}

      {devConfirm && (
        <div className="admin__modal">
          <div className="admin__modal-box">
            <h3>Rostdan ham almashtirasizmi?</h3>
            {newUrl && <p>Server: <b>{device?.api_url || '—'}</b> → <b>{newUrl}</b></p>}
            {newSerial && <p>Seriya: <b>{device?.serial || '—'}</b> → <b>{newSerial}</b></p>}
            <p>Secret: <b>{devForm.secret.trim() ? 'yangisi kiritildi' : 'o\'zgarmaydi'}</b></p>
            <ul>
              <li>Avval server yangi kalitlarni tekshiradi — qabul qilmasa, hech narsa o'zgarmaydi.</li>
              {newUrl && newUrl !== device?.api_url && (
                <li className="admin__warn">Seriya va secret yangi serverga yuboriladi — faqat ishonchli serverga o'ting.</li>
              )}
              {newUrl.startsWith('http://') && <li className="admin__warn">Manzil https emas — ma'lumotlar shifrlanmasdan yuboriladi.</li>}
              {((newSerial && newSerial !== device?.serial) || (newUrl && newUrl !== device?.api_url)) && (
                <li>Yuz keshi tozalanadi va yangi serverdan / qurilma nomidan qayta yuklanadi.</li>
              )}
              {(device?.measurements_pending > 0 || device?.photos_pending > 0) && (
                <li className="admin__warn">
                  Yuborilmagan: {device.measurements_pending} ta o'lchov, {device.photos_pending} ta rasm — ular yangi kalit bilan yuboriladi.
                </li>
              )}
              <li>Dastur qayta ishga tushadi (~15 soniya).</li>
            </ul>
            <div className="admin__row">
              <button type="button" className="admin__button admin__button--ghost" onClick={() => setDevConfirm(false)}>Yo'q, bekor qilish</button>
              <button type="button" className="admin__button admin__button--danger" onClick={saveDevice}>Ha, almashtirish</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default Admin;
