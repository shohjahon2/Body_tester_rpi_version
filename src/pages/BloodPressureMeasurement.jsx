import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import Button from '../components/Button';
import '../styles/pages/_blood-pressure-measurement.scss';
import {
  SHOW_RESULT_MS, goToNextMeasurement, scheduleRetryOrHome, failureStatus,
} from '../utils/measurementFlow';
import { playVoice, stopVoice } from '../utils/voice';

const API_BASE_URL = 'http://localhost:8000';
const KIYDIM_DELAY_MS = 3000;       // "Kiydim" tugmasi shuncha vaqtdan keyin chiqadi
const POLL_MS = 2000;
const ATTEMPT_TIMEOUT_MS = 120000;  // tonometr shu vaqtda natija bermasa — urinish omadsiz

// Bosqichlar: wear (manjetani taqish, "Kiydim") -> measuring -> done -> avtomatik o'tish.
// Omadsiz bo'lsa (tonometr xato kodi yoki vaqt tugadi): 3 martagacha o'zi qayta
// o'lchaydi (manjeta taqilgan, "Kiydim" qayta so'ralmaydi), keyin bosh sahifa.
const BloodPressureMeasurement = () => {
  const navigate = useNavigate();

  // Jarayon ovozi: sahifa ochilishi bilan boshlanadi, taymerlar uni kutmaydi
  useEffect(() => {
    playVoice('blood-pressure');
    return stopVoice;
  }, []);
  const [phase, setPhase] = useState('wear');
  const [showKiydim, setShowKiydim] = useState(false);
  const [attempt, setAttempt] = useState(-1); // -1: hali "Kiydim" bosilmagan
  const [systolic, setSystolic] = useState('');
  const [diastolic, setDiastolic] = useState('');
  const [pulse, setPulse] = useState('');

  useEffect(() => {
    const timer = setTimeout(() => setShowKiydim(true), KIYDIM_DELAY_MS);
    return () => clearTimeout(timer);
  }, []);

  // Har bir urinish: tonometrni ishga tushirish va natijani kutish
  useEffect(() => {
    if (attempt < 0) return undefined;
    let cancelled = false;
    let poll = null;
    const timers = [];
    const schedule = (fn, ms) => timers.push(setTimeout(() => !cancelled && fn(), ms));
    const startedAt = Date.now();
    let finished = false;

    setPhase('measuring');
    setSystolic('');
    setDiastolic('');
    setPulse('');

    const fail = (reason) => {
      finished = true;
      clearInterval(poll);
      console.warn('Bosim o\'lchanmadi:', reason);
      const final = scheduleRetryOrHome({
        attempt, retry: () => setAttempt((a) => a + 1), navigate, schedule,
      });
      setPhase(final ? 'failed' : 'retrying');
    };

    const check = async () => {
      if (finished) return;
      if (Date.now() - startedAt > ATTEMPT_TIMEOUT_MS) { fail('vaqt tugadi'); return; }
      try {
        const res = await fetch(`${API_BASE_URL}/blood-pressure`);
        const data = await res.json();
        if (cancelled || finished) return;
        if (data.error) { fail(data.error); return; }
        if (data.systolic !== '0' && data.systolic !== 0) {
          finished = true;
          clearInterval(poll);
          setSystolic(data.systolic);
          setDiastolic(data.diastolic);
          setPulse(data.pulse);
          setPhase('done');
          schedule(() => {
            localStorage.setItem('bloodPressureSystolic', data.systolic);
            localStorage.setItem('bloodPressureDiastolic', data.diastolic);
            localStorage.setItem('pulse', data.pulse);
            goToNextMeasurement(navigate);
          }, SHOW_RESULT_MS);
        }
      } catch (err) {
        console.error("Ma'lumot olishda xatolik:", err);
      }
    };

    fetch(`${API_BASE_URL}/start-bp`)
      .then((res) => {
        if (cancelled) return;
        if (!res.ok) { fail('tonometr ishga tushmadi'); return; }
        poll = setInterval(check, POLL_MS);
      })
      .catch(() => !cancelled && fail('server bilan aloqa yo\'q'));

    return () => {
      cancelled = true;
      clearInterval(poll);
      timers.forEach((t) => clearTimeout(t));
    };
  }, [attempt, navigate]);

  const isError = phase === 'retrying' || phase === 'failed';
  const instruction = {
    wear: "Iltimos qon bosimi va puls miqdorini o'lchash uchun bosim qopchasini qo'lingizga kiying",
    measuring: "O'lchash jarayoni ketmoqda, iltimos qimirlamay turing...",
    done: "O'lchash yakunlandi!",
    retrying: failureStatus("Bosim o'lchanmadi", attempt, false),
    failed: failureStatus("Bosim o'lchanmadi", attempt, true),
  }[phase];
  const placeholder = phase === 'measuring' ? '...' : '--';

  return (
    <div className="blood-pressure-measurement">
      <div className="blood-pressure-measurement__container">
        <div className="blood-pressure-measurement__content">
          <div className="blood-pressure-measurement__instructions">
            <p className={`blood-pressure-measurement__text ${isError ? 'is-error' : ''} ${phase === 'done' ? 'is-done' : ''}`}
               aria-live="polite">
              {instruction}
            </p>
          </div>

          <div className="blood-pressure-measurement__display">
            <div className={`blood-pressure-measurement__display-box ${phase === 'measuring' ? 'measuring' : ''}`}>
              <div className="blood-pressure-measurement__display-section">
                <h3 className="blood-pressure-measurement__display-title">Qon bosimi</h3>
                <div className="blood-pressure-measurement__display-content">
                  <img
                    src="/assets/icons/bloodPressure_b.svg"
                    alt="Blood pressure icon"
                    className="blood-pressure-measurement__display-icon"
                  />
                  <span className="blood-pressure-measurement__display-value">{systolic || placeholder}</span>
                  <span className="blood-pressure-measurement__display-separator">/</span>
                  <span className="blood-pressure-measurement__display-value">{diastolic || placeholder}</span>
                  <span className="blood-pressure-measurement__display-unit">mmHg</span>
                </div>
              </div>

              <div className="blood-pressure-measurement__display-section">
                <h3 className="blood-pressure-measurement__display-title">Puls miqdori</h3>
                <div className="blood-pressure-measurement__display-content">
                  <img
                    src="/assets/icons/bloodOxygen_b.svg"
                    alt="Pulse icon"
                    className="blood-pressure-measurement__display-icon"
                  />
                  <span className="blood-pressure-measurement__display-value">{pulse || placeholder}</span>
                  <span className="blood-pressure-measurement__display-unit">bpm</span>
                </div>
              </div>
            </div>
          </div>

          <div className="blood-pressure-measurement__illustration">
            <img
              src="/assets/imgs/pressure.webp"
              alt="Instructions for cuff placement"
              className="blood-pressure-measurement__image"
            />
          </div>

          {phase === 'wear' && showKiydim && (
            <div className="blood-pressure-measurement__buttons">
              <Button
                onClick={() => setAttempt(0)}
                className="blood-pressure-measurement__button blood-pressure-measurement__button--kiydim"
              >
                Kiydim
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default BloodPressureMeasurement;
