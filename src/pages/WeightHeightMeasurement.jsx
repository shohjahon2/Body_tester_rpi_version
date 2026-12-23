import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import '../styles/pages/_weight-height-measurement.scss';
import {
  SHOW_RESULT_MS, goToNextMeasurement, scheduleRetryOrHome, failureStatus,
} from '../utils/measurementFlow';
import { playVoice, stopVoice } from '../utils/voice';

const API_BASE_URL = 'http://localhost:8000';
const PREPARE_SECONDS = 5;   // taroziga chiqib, qaddini rostlash uchun vaqt
const SAMPLES = 10;          // backend HW_SAMPLES bilan bir xil
const SAMPLE_MS = 400;       // backend: bo'y so'rovi 0.1 s + HW_INTERVAL 0.3 s

// Harorat sahifasi bilan bir xil: prepare (5 s sanoq) -> measuring (10 ta o'lchov)
// -> done -> avtomatik o'tish. Omadsiz bo'lsa: 3 martagacha qayta, keyin bosh sahifa.
// Datchiklar faqat shu sahifa so'raganda o'qiladi.
const WeightHeightMeasurement = () => {
  const navigate = useNavigate();

  // Jarayon ovozi: sahifa ochilishi bilan boshlanadi, taymerlar uni kutmaydi
  useEffect(() => {
    playVoice('weight-height');
    return stopVoice;
  }, []);
  const [phase, setPhase] = useState('prepare');
  const [countdown, setCountdown] = useState(PREPARE_SECONDS);
  const [progress, setProgress] = useState(0);
  const [weight, setWeight] = useState(null);
  const [height, setHeight] = useState(null);
  const [errorText, setErrorText] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const timers = [];
    const schedule = (fn, ms) => timers.push(setTimeout(() => !cancelled && fn(), ms));

    const fail = (text) => {
      setErrorText(text);
      const final = scheduleRetryOrHome({
        attempt, retry: () => setAttempt((a) => a + 1), navigate, schedule,
      });
      setPhase(final ? 'failed' : 'retrying');
    };

    setPhase('prepare');
    setCountdown(PREPARE_SECONDS);
    setProgress(0);
    setWeight(null);
    setHeight(null);
    setErrorText('');

    // 1) 5 soniyalik teskari sanoq
    for (let s = 1; s <= PREPARE_SECONDS; s++) {
      schedule(() => setCountdown(PREPARE_SECONDS - s), s * 1000);
    }

    // 2) 10 ta o'lchov — o'rtachani backend hisoblaydi (~4 s, ko'pi bilan 10 s)
    schedule(async () => {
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
          schedule(() => {
            localStorage.setItem('weight', w);
            localStorage.setItem('height', h);
            goToNextMeasurement(navigate);
          }, SHOW_RESULT_MS);
        } else {
          fail(!w && !h ? "Vazn va bo'y o'lchanmadi" : !w ? "Vazn o'lchanmadi" : "Bo'y o'lchanmadi");
        }
      } catch (err) {
        clearInterval(tick);
        console.error('Vazn/bo\'y o\'lchanmadi:', err);
        if (!cancelled) fail("Datchiklardan o'qib bo'lmadi");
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
    retrying: failureStatus(errorText, attempt, false),
    failed: failureStatus(errorText, attempt, true),
  }[phase];
  const isError = phase === 'retrying' || phase === 'failed';

  return (
    <div className="weight-height-measurement">
      <div className="weight-height-measurement__container">
        <div className="weight-height-measurement__content">
          <div className="weight-height-measurement__instructions">
            <p className="weight-height-measurement__text">Og'irlik hamda boʻy oʻlchanmoqda.</p>
            <p className="weight-height-measurement__text">Iltimos qaddingizni rostlagan holda to'g'riga qarab turing</p>
          </div>

          <div className="weight-height-measurement__display">
            <div className={`weight-height-measurement__display-box is-${isError ? 'error' : phase}`}>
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
                    width: isError ? '0%'
                      : phase === 'prepare'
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
        </div>
      </div>
    </div>
  );
};

export default WeightHeightMeasurement;
