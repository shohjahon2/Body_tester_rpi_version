import React, { useRef } from 'react';
import { useNavigate } from 'react-router-dom';

// Yashirin admin kirishi: logotipga 3 soniya ichida 5 marta bosish.
const ADMIN_TAPS = 5;
const ADMIN_TAP_WINDOW_MS = 3000;

const Header = () => {
  const navigate = useNavigate();
  const tapsRef = useRef([]);

  const onLogoTap = () => {
    const now = Date.now();
    tapsRef.current = [...tapsRef.current, now].filter((t) => now - t < ADMIN_TAP_WINDOW_MS);
    if (tapsRef.current.length >= ADMIN_TAPS) {
      tapsRef.current = [];
      navigate('/admin');
    }
  };

  return (
    <header className="header">
      <div className="header__container">
        <img
          src="/assets/icons/main_header_icon.svg"
          alt="Header Icon"
          className="header__icon"
          onClick={onLogoTap}
          draggable={false}
        />
      </div>
    </header>
  );
};

export default Header;
