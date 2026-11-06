import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import Button from '../components/Button';
import '../styles/pages/_weight-height-measurement.scss';

const API_BASE_URL = 'http://localhost:8000';
const PREPARE_SECONDS = 5;   // taroziga chiqib, qaddini rostlash uchun vaqt
const SAMPLES = 10;          // backend HW_SAMPLES bilan bir xil
const SAMPLE_MS = 400;       // backend: bo'y so'rovi 0.1 s + HW_INTERVAL 0.3 s
const SHOW_RESULT_MS = 3000; // natija ko'rsatilgach, keyingi sahifagacha

// Harorat sahifasi bilan bir xil: prepare (5 s sanoq) -> measuring (10 ta o'lchov)
// -> done -> avtomatik o'tish; o'lchab bo'lmasa -> error (qayta urinish).
// Datchiklar faqat shu sahifa so'raganda o'qiladi.
const WeightHeightMeasurement = () => {
  const navigate = useNavigate();
  const [phase, setPhase] = useState('prepare');
  const [countdown, setCountdown] = useState(PREPARE_SECONDS);
  const [progress, setProgress] = useState(0);
  const [weight, setWeight] = useState(null);
  const [height, setHeight] = useState(null);
  const [errorText, setErrorText] = useState('');
  const [attempt, setAttempt] = useState(0); // "Qayta o'lchash" bosilganda oshadi

  const goNext = useCallback((w, h) => {
    localStorage.setItem('weight', w);
    localStorage.setItem('height', h);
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
    setWeight(null);
    setHeight(null);
    setErrorText('');

    // 1) 5 soniyalik teskari sanoq
    for (let s = 1; s <= PREPARE_SECONDS; s++) {
      timers.push(setTimeout(() => !cancelled && setCountdown(PREPARE_SECONDS - s), s * 1000));
    }

    // 2) 10 ta o'lchov — o'rtachani backend hisoblaydi (~4 s)
    timers.push(setTimeout(async () => {
      if (cancelled) return;
      setPhase('measuring');
      const tick = setInterval(() => setProgress((p) => Math.min(p + 1, SAMPLES - 1)), SAMPLE_MS);
      timers.push(tick);
      try {
        const res = await fetch(`${API_BASE_URL}/weight-height/measure`);
        const data = await res.json();
        clearInterval(tick);
        if (cancelled) return;

        const w = data.weight != null ? data.weight.toFixed(1) : null;
        const h = data.height != null ? data.height.toFixed(1) : null;
        setWeight(w);
        setHeight(h);
        setProgress(SAMPLES);

        if (w && h) {
          // 3) Natija, so'ng avtomatik o'tish
          setPhase('done');
          timers.push(setTimeout(() => !cancelled && goNext(w, h), SHOW_RESULT_MS));
        } else {
          setErrorText(!w && !h ? "Vazn va bo'y o'lchanmadi" : !w ? "Vazn o'lchanmadi" : "Bo'y o'lchanmadi");
          setPhase('error');
        }
      } catch (err) {
        clearInterval(tick);
        console.error('Vazn/bo\'y o\'lchanmadi:', err);
        if (!cancelled) {
          setErrorText("Datchiklardan o'qib bo'lmadi");
          setPhase('error');
        }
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
    error: errorText,
  }[phase];

  return (
    <div className="weight-height-measurement">
      <div className="weight-height-measurement__container">
        <div className="weight-height-measurement__content">
          <div className="weight-height-measurement__instructions">
            <p className="weight-height-measurement__text">Og'irlik hamda boʻy oʻlchanmoqda.</p>
            <p className="weight-height-measurement__text">Iltimos qaddingizni rostlagan holda to'g'riga qarab turing</p>
          </div>

          <div className="weight-height-measurement__display">
            <div className={`weight-height-measurement__display-box is-${phase}`}>
              <h3 className="weight-height-measurement__display-title">Og'irlik va bo'y</h3>
              <div className="weight-height-measurement__display-content">
                <div className="weight-height-measurement__display-row">
                  <img src="/assets/icons/weight_b.svg" alt="Weight" className="weight-height-measurement__display-icon" />
                  <span className="weight-height-measurement__display-value" aria-live="polite">{weight ?? '--'}</span>
                  <span className="weight-height-measurement__display-unit">kg</span>
                </div>
                <div className="weight-height-measurement__display-row">
                  <img src="/assets/icons/height_b.svg" alt="Height" className="weight-height-measurement__display-icon" />
                  <span className="weight-height-measurement__display-value" aria-live="polite">{height ?? '--'}</span>
                  <span className="weight-height-measurement__display-unit">sm</span>
                </div>
              </div>
              <p className="weight-height-measurement__status">{status}</p>
              <div className="weight-height-measurement__progress" aria-hidden="true">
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

          <div className="weight-height-measurement__illustration">
            <img src="/assets/imgs/height.webp" alt="Measurement" className="weight-height-measurement__image" />
          </div>

          {phase === 'error' && (
            <div className="weight-height-measurement__button-wrapper">
              <Button onClick={() => setAttempt((a) => a + 1)} className="weight-height-measurement__button">
                Qayta o'lchash
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default WeightHeightMeasurement;
