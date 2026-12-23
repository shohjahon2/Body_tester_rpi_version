import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import '../styles/pages/_oxygen-measurement.scss';
import {
  SHOW_RESULT_MS, goToNextMeasurement, scheduleRetryOrHome, failureStatus,
} from '../utils/measurementFlow';
import { playVoice, stopVoice } from '../utils/voice';

const API_BASE_URL = 'http://127.0.0.1:8000';
const POLL_MS = 500;
const ATTEMPT_TIMEOUT_MS = 45000; // shu vaqtda natija chiqmasa — urinish omadsiz
const MAX_ERRORS_IN_ROW = 3;      // datchik ketma-ket shuncha xato bersa — urinish omadsiz

// Bosqichlar: waiting (barmoq kutilmoqda) / measuring -> done -> avtomatik o'tish.
// Omadsiz bo'lsa: 3 martagacha qayta, keyin bosh sahifa.
const OxygenMeasurement = () => {
  const navigate = useNavigate();

  // Jarayon ovozi: sahifa ochilishi bilan boshlanadi, taymerlar uni kutmaydi
  useEffect(() => {
    playVoice('oxygen');
    return stopVoice;
  }, []);
  const [phase, setPhase] = useState('waiting');
  const [oxygen, setOxygen] = useState('--');
  const [progress, setProgress] = useState(0);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let poll = null;
    const timers = [];
    const schedule = (fn, ms) => timers.push(setTimeout(() => !cancelled && fn(), ms));
    const startedAt = Date.now();
    let errorsInRow = 0;
    let finished = false;

    setPhase('waiting');
    setOxygen('--');
    setProgress(0);

    const fail = () => {
      finished = true;
      clearInterval(poll);
      const final = scheduleRetryOrHome({
        attempt, retry: () => setAttempt((a) => a + 1), navigate, schedule,
      });
      setPhase(final ? 'failed' : 'retrying');
    };

    const fetchOxygen = async () => {
      if (finished) return;
      if (Date.now() - startedAt > ATTEMPT_TIMEOUT_MS) { fail(); return; }
      try {
        // timestamp — so'rov keshlanmasin
        const res = await fetch(`${API_BASE_URL}/oxygen?t=${Date.now()}`);
        const data = await res.json();
        if (cancelled || finished) return;

        if (data.status === 'error') {
          errorsInRow += 1;
          if (errorsInRow >= MAX_ERRORS_IN_ROW) fail();
          return;
        }
        errorsInRow = 0;
        setProgress(data.progress || 0);

        if (data.status === 'completed') {
          finished = true;
          clearInterval(poll);
          setOxygen(data.oxygen);
          setProgress(10);
          setPhase('done');
          schedule(() => {
            localStorage.setItem('oxygen', data.oxygen);
            goToNextMeasurement(navigate);
          }, SHOW_RESULT_MS);
        } else if (data.status === 'measuring') {
          setPhase('measuring');
        } else {
          setPhase('waiting'); // barmoq yo'q
          setProgress(0);
        }
      } catch (err) {
        if (cancelled || finished) return;
        errorsInRow += 1;
        if (errorsInRow >= MAX_ERRORS_IN_ROW) fail();
      }
    };

    // Har bir urinish toza boshlanadi: backenddagi oldingi o'lchovlar tozalanadi
    fetch(`${API_BASE_URL}/oxygen/reset`, { method: 'POST' })
      .catch((e) => console.error('Reset failed', e))
      .finally(() => {
        if (cancelled) return;
        fetchOxygen();
        poll = setInterval(fetchOxygen, POLL_MS);
      });

    return () => {
      cancelled = true;
      clearInterval(poll);
      timers.forEach((t) => clearTimeout(t));
    };
  }, [attempt, navigate]);

  const isError = phase === 'retrying' || phase === 'failed';
  const message = {
    waiting: { text: "Barmog'ingizni sensorga qo'ying", color: '#ff4d4f' },
    measuring: { text: `Jarayon: ${progress * 10}%`, color: null },
    done: { text: "O'lchash yakunlandi!", color: '#4CAF50' },
    retrying: { text: failureStatus("Kislorod o'lchanmadi", attempt, false), color: '#ff4d4f' },
    failed: { text: failureStatus("Kislorod o'lchanmadi", attempt, true), color: '#ff4d4f' },
  }[phase];

  return (
    <div className="oxygen-measurement">
      <div className="oxygen-measurement__container">
        <div className="oxygen-measurement__content">
          <div className="oxygen-measurement__instructions">
            <p className="oxygen-measurement__text" aria-live="polite">
              {message.color
                ? <span style={{ color: message.color, fontWeight: 'bold' }}>{message.text}</span>
                : message.text}
            </p>
          </div>

          <div className="oxygen-measurement__display">
            <div className={`oxygen-measurement__display-box ${phase === 'measuring' ? 'loading' : ''} ${phase === 'done' ? 'completed' : ''}`}>
              <h3 className="oxygen-measurement__display-title">Kislorod miqdori</h3>
              <div className="oxygen-measurement__display-content">
                <img
                  src="/assets/icons/amountOfOxyghen.svg"
                  alt="Oxygen"
                  className={`oxygen-measurement__display-icon ${phase === 'measuring' ? 'pulse' : ''}`}
                />
                <div className="oxygen-measurement__display-value">{oxygen || '--'}</div>
                <span className="oxygen-measurement__display-unit">%</span>
              </div>

              <div className="progress-container" style={{ width: '100%', height: '8px', background: '#eee', marginTop: '15px', borderRadius: '4px', overflow: 'hidden' }}>
                <div style={{
                  width: isError ? '0%' : `${progress * 10}%`,
                  height: '100%',
                  background: phase === 'done' ? '#4CAF50' : '#2196F3',
                  transition: 'width 0.4s ease-out',
                }} />
              </div>
            </div>
          </div>

          <div className="oxygen-measurement__illustration">
            <img
              src="/assets/imgs/blood_test_finger.webp"
              alt="Blood oxygen"
              className="oxygen-measurement__image"
            />
          </div>
        </div>
      </div>
    </div>
  );
};

export default OxygenMeasurement;
