// Jarayon ovozlari (public/assets/voice/<nom>.mp3).
// Ovoz fon rejimida chalinadi: sahifa taymerlari ovoz BOSHLANGAN paytdan
// hisoblanadi, ovoz tugashini hech narsa kutmaydi.

let current = null;

/** Oldingi ovozni to'xtatib, yangisini darhol boshlaydi. */
export function playVoice(name) {
  stopVoice();
  const audio = new Audio(`/assets/voice/${name}.mp3`);
  current = audio;
  audio.play().catch((err) => console.warn(`Ovoz chalinmadi (${name}):`, err));
  return audio;
}

/** Joriy ovozni to'xtatadi. */
export function stopVoice() {
  if (current) {
    current.pause();
    current = null;
  }
}
