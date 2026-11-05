import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import Button from '../components/Button';
import '../styles/pages/_temperature-measurement.scss';

const API_BASE_URL = 'http://localhost:8000';
const PREPARE_SECONDS = 5;   // peshonani datchikka tutish uchun vaqt
const SAMPLES = 10;          // backend TEMP_SAMPLES bilan bir xil
const SAMPLE_MS = 300;       // backend TEMP_INTERVAL bilan bir xil
const SHOW_RESULT_MS = 3000; // natija ko'rsatilgach, keyingi sahifagacha

// Bosqichlar: prepare (5 s sanoq) -> measuring (10 ta o'lchov) -> done -> avtomatik o'tish
//                                                              \-> error (qayta urinish)
const TemperatureMeasurement = () => {
  const navigate = useNavigate();
  const [phase, setPhase] = useState('prepare');
  const [countdown, setCountdown] = useState(PREPARE_SECONDS);
  const [progress, setProgress] = useState(0);
  const [temperature, setTemperature] = useState(null);
  const [attempt, setAttempt] = useState(0); // "Qayta o'lchash" bosilganda oshadi

  const goNext = useCallback((value) => {
    localStorage.setItem('temperature', value);
    const isAllMeasurementsMode = localStorage.getItem('isAllMeasurementsMode') === 'true';

    if (isAllMeasurementsMode) {
      const measurementQueue = JSON.parse(localStorage.getItem('measurementQueue') || '[]');
      const currentIndex = parseInt(localStorage.getItem('currentMeasurementIndex') || '0');
      const nextIndex = currentIndex + 1;

      if (nextIndex < measurementQueue.length) {
        localStorage.setItem('currentMeasurementIndex', nextIndex.toString());
        navigate(`/measurement/${measurementQueue[nextIndex]}`);
      } else {
        localStorage.removeItem('measurementQueue');
        localStorage.removeItem('currentMeasurementIndex');
        localStorage.removeItem('isAllMeasurementsMode');
        navigate('/success');
      }
    } else {
      navigate('/success');
    }
  }, [navigate]);

  useEffect(() => {
    let cancelled = false;
    const timers = [];

    setPhase('prepare');
    setCountdown(PREPARE_SECONDS);
    setProgress(0);
    setTemperature(null);

    // 1) 5 soniyalik teskari sanoq
    for (let s = 1; s <= PREPARE_SECONDS; s++) {
      timers.push(setTimeout(() => !cancelled && setCountdown(PREPARE_SECONDS - s), s * 1000));
    }

    // 2) 10 ta o'lchov — o'rtachani backend hisoblaydi (~3 s)
    timers.push(setTimeout(async () => {
      if (cancelled) return;
      setPhase('measuring');
      const tick = setInterval(() => setProgress((p) => Math.min(p + 1, SAMPLES - 1)), SAMPLE_MS);
      timers.push(tick);
      try {
        const res = await fetch(`${API_BASE_URL}/temperature/measure`);
        const data = await res.json();
        clearInterval(tick);
        if (cancelled) return;
        if (!res.ok || !(data.temperature > 0)) throw new Error(data.detail || 'xato');

        // 3) Natija, so'ng avtomatik o'tish
        const value = data.temperature.toFixed(1);
        setProgress(SAMPLES);
        setTemperature(value);
        setPhase('done');
        timers.push(setTimeout(() => !cancelled && goNext(value), SHOW_RESULT_MS));
      } catch (err) {
        clearInterval(tick);
        console.error('Harorat o\'lchanmadi:', err);
        if (!cancelled) setPhase('error');
      }
    }, PREPARE_SECONDS * 1000));

    return () => {
      cancelled = true;
      timers.forEach((t) => { clearTimeout(t); clearInterval(t); });
    };
  }, [attempt, goNext]);

  const status = {
    prepare: `O'lchash ${countdown} soniyadan keyin boshlanadi`,
    measuring: `O'lchanmoqda… ${progress}/${SAMPLES}`,
    done: `${SAMPLES} ta o'lchovning o'rtachasi`,
    error: "Datchikdan o'qib bo'lmadi",
  }[phase];

  return (
    <div className="temperature-measurement">
      <div className="temperature-measurement__container">
        <div className="temperature-measurement__content">
          <div className="temperature-measurement__instructions">
            <p className="temperature-measurement__text">
              Iltimos tana haroratingizni o'lchash uchun ko'rsatilgan joyga peshonangizni tuting
            </p>
          </div>

          <div className="temperature-measurement__display">
            <div className={`temperature-measurement__display-box is-${phase}`}>
              <h3 className="temperature-measurement__display-title">Tana harorati</h3>
              <div className="temperature-measurement__display-content">
                <img
                  src="/assets/icons/temperature_b.svg"
                  alt="Temperature"
                  className="temperature-measurement__display-icon"
                />
                <span className="temperature-measurement__display-value" aria-live="polite">
                  {temperature ?? '--'}
                </span>
                <span className="temperature-measurement__display-unit">°C</span>
              </div>
              <p className="temperature-measurement__status">{status}</p>
              <div className="temperature-measurement__progress" aria-hidden="true">
                <span
                  style={{
                    width: phase === 'prepare'
                      ? `${((PREPARE_SECONDS - countdown) / PREPARE_SECONDS) * 100}%`
                      : `${(progress / SAMPLES) * 100}%`,
                  }}
                />
              </div>
            </div>
          </div>

          <div className="temperature-measurement__illustration">
            <img
              src="/assets/imgs/temperature.webp"
              alt="Temperature measurement"
              className="temperature-measurement__image"
            />
          </div>

          {phase === 'error' && (
            <div className="temperature-measurement__button-wrapper">
              <Button
                onClick={() => setAttempt((a) => a + 1)}
                className="temperature-measurement__button"
              >
                Qayta o'lchash
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default TemperatureMeasurement;
