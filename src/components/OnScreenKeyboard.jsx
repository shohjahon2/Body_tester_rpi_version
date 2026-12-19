import React, { useRef, useState } from 'react';
import '../styles/components/_on-screen-keyboard.scss';

// Sahifa ichidagi ekran klaviaturasi. Kiosk (fullscreen) rejimida tizim
// klaviaturasi (squeekboard) chiqmaydi, shuning uchun parol shu orqali
// yoziladi. Tugmalar onPointerDown'da ishlaydi va fokusni o'g'irlamaydi.
const ROWS = [
  ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0'],
  ['q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p'],
  ['a', 's', 'd', 'f', 'g', 'h', 'j', 'k', 'l', '-'],
  ['z', 'x', 'c', 'v', 'b', 'n', 'm', '.', "'", '@'],  // ' — o'zbekcha ismlar (G'ulom, O'tkir)
];

// autoCapitalize: so'z boshida (bo'sh yoki bo'sh joydan keyin) katta harf.
// ⇧: 1-bosish — bitta katta harf, 2-bosish — doimiy (Caps Lock ⇪), 3-bosish — o'chadi.
// extraKeys: pastki qatorga qo'shimcha belgilar (masalan secret uchun '_').
const SHIFT_NEXT = { off: 'once', once: 'lock', lock: 'off' };

const OnScreenKeyboard = ({ value, onChange, onEnter, enterLabel = 'OK', onClose, autoCapitalize = false, extraKeys = [] }) => {
  const [shiftMode, setShiftMode] = useState('off');
  // Tez-tez bosilganda (qayta chizilishdan oldin) belgilar yo'qolmasin —
  // oxirgi qiymat ref'da saqlanadi, prop esa har chizilishda uni yangilaydi.
  const valueRef = useRef(value);
  valueRef.current = value;
  const emit = (next) => {
    valueRef.current = next;
    onChange(next);
  };
  const wordStart = autoCapitalize && (value === '' || value.endsWith(' '));
  const shift = shiftMode === 'lock' || ((shiftMode === 'once') !== wordStart);

  const press = (e, fn) => {
    e.preventDefault(); // input fokusda qolsin
    fn();
  };

  const type = (ch) => {
    emit(valueRef.current + (shift ? ch.toUpperCase() : ch));
    if (shiftMode === 'once') setShiftMode('off');
  };

  return (
    <div className="osk" onPointerDown={(e) => e.preventDefault()}>
      {ROWS.map((row, i) => (
        <div className="osk__row" key={i}>
          {row.map((ch) => (
            <button type="button" key={ch} className="osk__key"
              onPointerDown={(e) => press(e, () => type(ch))}>
              {shift ? ch.toUpperCase() : ch}
            </button>
          ))}
        </div>
      ))}
      <div className="osk__row">
        <button type="button" className={`osk__key osk__key--wide ${shift ? 'osk__key--on' : ''}`}
          onPointerDown={(e) => press(e, () => setShiftMode((m) => SHIFT_NEXT[m]))}>
          {shiftMode === 'lock' ? '⇪ AA' : '⇧ Aa'}
        </button>
        {extraKeys.map((ch) => (
          <button type="button" key={ch} className="osk__key"
            onPointerDown={(e) => press(e, () => emit(valueRef.current + ch))}>{ch}</button>
        ))}
        {onClose && (
          <button type="button" className="osk__key osk__key--wide"
            onPointerDown={(e) => press(e, onClose)}>Yopish</button>
        )}
        <button type="button" className="osk__key osk__key--space"
          onPointerDown={(e) => press(e, () => emit(valueRef.current + ' '))}>bo'sh joy</button>
        <button type="button" className="osk__key osk__key--wide"
          onPointerDown={(e) => press(e, () => emit(valueRef.current.slice(0, -1)))}>⌫</button>
        {onEnter && (
          <button type="button" className="osk__key osk__key--wide osk__key--enter"
            onPointerDown={(e) => press(e, onEnter)}>{enterLabel}</button>
        )}
      </div>
    </div>
  );
};

export default OnScreenKeyboard;
