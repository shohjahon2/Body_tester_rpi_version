import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import Button from '../components/Button';
import '../styles/pages/_age-input.scss';
import { playVoice, stopVoice } from '../utils/voice';

// Kiosk API: yosh serverga yuborilmaydi — u tug'ilgan sanadan serverning
// o'zi hisoblaydi. Shuning uchun ANIQ sana olinadi, ISO 8601 ko'rinishida
// ("1992-05-17"). Kelajakdagi sana va 120 yoshdan katta sana server
// tomonidan rad etiladi — shu chegaralar tanlashda ham qo'yiladi.
//
// Sensorli ekran uchun: brauzer kalendari o'rniga katta tugmalar bilan
// 3 bosqich — yil (avval o'n yillik), oy, kun.

const MONTHS = [
  'Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun',
  'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr',
];
const MAX_AGE = 120;

const pad = (n) => String(n).padStart(2, '0');
// toISOString() UTC ga o'tkazib, sanani bir kunga surib yuborishi mumkin —
// shuning uchun qo'lda yig'iladi.
const toIso = (y, m, d) => `${y}-${pad(m + 1)}-${pad(d)}`;
const daysInMonth = (y, m) => new Date(y, m + 1, 0).getDate();

const AgeInput = () => {
  const navigate = useNavigate();

  // Jarayon ovozi: sahifa ochilishi bilan boshlanadi, taymerlar uni kutmaydi
  useEffect(() => {
    playVoice('age');
    return stopVoice;
  }, []);
  const today = new Date();
  const maxYear = today.getFullYear();
  const minYear = maxYear - MAX_AGE;

  const [step, setStep] = useState('decade'); // decade | year | month | day
  const [decade, setDecade] = useState(null);
  const [year, setYear] = useState(null);
  const [month, setMonth] = useState(null); // 0..11
  const [day, setDay] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    // Kiosk API: yuz orqali taniqli bemor (patientId bor, hali
    // ro'yxatdan o'tkazilishi kerak bo'lgan pendingEmbedding yo'q) —
    // tug'ilgan sanasi allaqachon backendda bor, qayta so'ralmaydi.
    const known = localStorage.getItem('patientId') && !localStorage.getItem('pendingEmbedding');
    if (known) {
      navigate('/selection', { replace: true });
    }
  }, [navigate]);

  // Chegaradan tashqaridagi sana tanlanmasin
  const isFutureMonth = (y, m) =>
    y === maxYear && m > today.getMonth();
  const isTooOldMonth = (y, m) =>
    y === minYear && m < today.getMonth();
  const isDayAllowed = (y, m, d) => {
    if (y === maxYear && m === today.getMonth() && d > today.getDate()) return false;
    if (y === minYear && m === today.getMonth() && d < today.getDate()) return false;
    return true;
  };

  const decades = [];
  for (let d = Math.floor(maxYear / 10) * 10; d >= Math.floor(minYear / 10) * 10; d -= 10) {
    decades.push(d);
  }
  decades.reverse(); // eskidan yangiga: 1900-09 ... 2020-29

  const chooseDecade = (d) => {
    setDecade(d);
    setStep('year');
    setError('');
  };

  const chooseYear = (y) => {
    setYear(y);
    // Oy/kun yangi yilga mos kelmasa — tozalanadi
    if (month !== null && (isFutureMonth(y, month) || isTooOldMonth(y, month))) {
      setMonth(null);
      setDay(null);
    }
    setStep(month === null ? 'month' : 'day');
    setError('');
  };

  const chooseMonth = (m) => {
    setMonth(m);
    if (day !== null && (day > daysInMonth(year, m) || !isDayAllowed(year, m, day))) {
      setDay(null);
    }
    setStep('day');
    setError('');
  };

  const chooseDay = (d) => {
    setDay(d);
    setError('');
  };

  const complete = year !== null && month !== null && day !== null;

  const handleNext = () => {
    if (!complete) {
      setError("Iltimos, tug'ilgan yil, oy va kunni tanlang");
      return;
    }
    localStorage.setItem('birthDate', toIso(year, month, day));
    navigate('/selection');
  };

  const renderGrid = () => {
    if (step === 'decade') {
      return (
        <div className="age-input__grid age-input__grid--decades">
          {decades.map((d) => (
            <button
              key={d}
              type="button"
              className={`age-input__cell ${decade === d ? 'is-selected' : ''}`}
              onClick={() => chooseDecade(d)}
            >
              {d}-{String(d + 9).slice(-2)}
            </button>
          ))}
        </div>
      );
    }

    if (step === 'year') {
      const years = [];
      for (let y = decade; y <= decade + 9; y++) years.push(y);
      return (
        <div className="age-input__grid age-input__grid--years">
          {years.map((y) => (
            <button
              key={y}
              type="button"
              disabled={y > maxYear || y < minYear}
              className={`age-input__cell ${year === y ? 'is-selected' : ''}`}
              onClick={() => chooseYear(y)}
            >
              {y}
            </button>
          ))}
        </div>
      );
    }

    if (step === 'month') {
      return (
        <div className="age-input__grid age-input__grid--months">
          {MONTHS.map((name, m) => (
            <button
              key={name}
              type="button"
              disabled={isFutureMonth(year, m) || isTooOldMonth(year, m)}
              className={`age-input__cell ${month === m ? 'is-selected' : ''}`}
              onClick={() => chooseMonth(m)}
            >
              {name}
            </button>
          ))}
        </div>
      );
    }

    const days = [];
    for (let d = 1; d <= daysInMonth(year, month); d++) days.push(d);
    return (
      <div className="age-input__grid age-input__grid--days">
        {days.map((d) => (
          <button
            key={d}
            type="button"
            disabled={!isDayAllowed(year, month, d)}
            className={`age-input__cell ${day === d ? 'is-selected' : ''}`}
            onClick={() => chooseDay(d)}
          >
            {d}
          </button>
        ))}
      </div>
    );
  };

  const stepTitle = {
    decade: "Tug'ilgan yilingiz qaysi o'n yillikda?",
    year: "Tug'ilgan yilingizni tanlang",
    month: "Tug'ilgan oyingizni tanlang",
    day: "Tug'ilgan kuningizni tanlang",
  }[step];

  return (
    <div className="age-input">
      <div className="age-input__container">
        <div className="age-input__content">
          <h2 className="age-input__title">{stepTitle}</h2>

          {/* Tanlangan sana — har bir qismini bosib, o'sha bosqichga qaytish mumkin */}
          <div className="age-input__summary">
            <button
              type="button"
              className={`age-input__chip ${step === 'decade' || step === 'year' ? 'is-active' : ''}`}
              onClick={() => setStep(decade === null ? 'decade' : 'year')}
            >
              {year ?? 'Yil'}
            </button>
            <button
              type="button"
              disabled={year === null}
              className={`age-input__chip ${step === 'month' ? 'is-active' : ''}`}
              onClick={() => setStep('month')}
            >
              {month !== null ? MONTHS[month] : 'Oy'}
            </button>
            <button
              type="button"
              disabled={month === null}
              className={`age-input__chip ${step === 'day' ? 'is-active' : ''}`}
              onClick={() => setStep('day')}
            >
              {day ?? 'Kun'}
            </button>
          </div>

          {renderGrid()}

          {step === 'year' && (
            <button type="button" className="age-input__back" onClick={() => setStep('decade')}>
              ‹ Boshqa o'n yillik
            </button>
          )}

          {error && <p className="age-input__error">{error}</p>}

          <div className="age-input__next-wrapper">
            <Button
              onClick={handleNext}
              className={`age-input__next-button ${complete ? '' : 'is-disabled'}`}
            >
              Keyingisi
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default AgeInput;
