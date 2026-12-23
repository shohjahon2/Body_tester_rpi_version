import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import '../styles/pages/_temperature-measurement.scss';
import {
  SHOW_RESULT_MS, goToNextMeasurement, scheduleRetryOrHome, failureStatus,
} from '../utils/measurementFlow';
import { playVoice, stopVoice } from '../utils/voice';

const API_BASE_URL = 'http://localhost:8000';
const PREPARE_SECONDS = 5;   // peshonani datchikka tutish uchun vaqt
const SAMPLES = 10;          // backend TEMP_SAMPLES bilan bir xil
const SAMPLE_MS = 300;       // backend TEMP_INTERVAL bilan bir xil

// Bosqichlar: prepare (5 s sanoq) -> measuring (10 ta o'lchov) -> done -> avtomatik o'tish
// Omadsiz bo'lsa: retrying (3 s dan keyin qayta) yoki 3-urinishdan keyin failed -> bosh sahifa
const TemperatureMeasurement = () => {
  const navigate = useNavigate();

  // Jarayon ovozi: sahifa ochilishi bilan boshlanadi, taymerlar uni kutmaydi
  useEffect(() => {
    playVoice('temperature');
    return stopVoice;
  }, []);
  const [phase, setPhase] = useState('prepare');
  const [countdown, setCountdown] = useState(PREPARE_SECONDS);
  const [progress, setProgress] = useState(0);
  const [temperature, setTemperature] = useState(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const timers = [];
    const schedule = (fn, ms) => timers.push(setTimeout(() => !cancelled && fn(), ms));

    setPhase('prepare');
    setCountdown(PREPARE_SECONDS);
    setProgress(0);
    setTemperature(null);

    // 1) 5 soniyalik teskari sanoq
    for (let s = 1; s <= PREPARE_SECONDS; s++) {
      schedule(() => setCountdown(PREPARE_SECONDS - s), s * 1000);
    }

    // 2) 10 ta o'lchov — o'rtachani backend hisoblaydi (~3 s)
    schedule(async () => {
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
        schedule(() => {
          localStorage.setItem('temperature', value);
          goToNextMeasurement(navigate);
        }, SHOW_RESULT_MS);
      } catch (err) {
        clearInterval(tick);
        console.error('Harorat o\'lchanmadi:', err);
        if (cancelled) return;
        const final = scheduleRetryOrHome({
          attempt, retry: () => setAttempt((a) => a + 1), navigate, schedule,
        });
        setPhase(final ? 'failed' : 'retrying');
      }
    }, PREPARE_SECONDS * 1000);

    return () => {
      cancelled = true;
      timers.forEach((t) => { clearTimeout(t); clearInterval(t); });
    };
  }, [attempt, navigate]);

  const status = {
    prepare: `O'lchash ${countdown} soniyadan keyin boshlanadi`,
    measuring: `O'lchanmoqda… ${progress}/${SAMPLES}`,
    done: `${SAMPLES} ta o'lchovning o'rtachasi`,
    retrying: failureStatus("Harorat o'lchanmadi", attempt, false),
    failed: failureStatus("Harorat o'lchanmadi", attempt, true),
  }[phase];
  const isError = phase === 'retrying' || phase === 'failed';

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
            <div className={`temperature-measurement__display-box is-${isError ? 'error' : phase}`}>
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
                    width: isError ? '0%'
                      : phase === 'prepare'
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
        </div>
      </div>
    </div>
  );
};

export default TemperatureMeasurement;
