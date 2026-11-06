// O'lchov sahifalari uchun umumiy oqim: keyingi o'lchovga o'tish, omadsiz
// o'lchovni qayta urinish va 3-urinishdan keyin bosh sahifaga qaytish.

export const MAX_ATTEMPTS = 3;          // har bir o'lchov uchun urinishlar soni
export const RETRY_DELAY_MS = 3000;     // xabar ko'rsatilgach, qayta urinishgacha
export const SHOW_RESULT_MS = 3000;     // natija ko'rsatilgach, keyingi sahifagacha

const SESSION_KEYS = [
  'userData', 'birthDate', 'gender',
  'temperature', 'weight', 'height', 'oxygen',
  'bloodPressureSystolic', 'bloodPressureDiastolic', 'pulse',
  'selectedMeasurement', 'patientId', 'pendingEmbedding',
  'measurementQueue', 'currentMeasurementIndex', 'isAllMeasurementsMode',
];

/** "Hammasini o'lchash" rejimida navbatdagi o'lchovga, aks holda yakuniy sahifaga. */
export function goToNextMeasurement(navigate) {
  const isAllMeasurementsMode = localStorage.getItem('isAllMeasurementsMode') === 'true';
  if (isAllMeasurementsMode) {
    const queue = JSON.parse(localStorage.getItem('measurementQueue') || '[]');
    const nextIndex = parseInt(localStorage.getItem('currentMeasurementIndex') || '0', 10) + 1;
    if (nextIndex < queue.length) {
      localStorage.setItem('currentMeasurementIndex', nextIndex.toString());
      navigate(`/measurement/${queue[nextIndex]}`);
      return;
    }
    localStorage.removeItem('measurementQueue');
    localStorage.removeItem('currentMeasurementIndex');
    localStorage.removeItem('isAllMeasurementsMode');
  }
  navigate('/success');
}

/** Joriy foydalanuvchi ma'lumotlarini tozalab, bosh sahifaga qaytadi. */
export function resetAndGoHome(navigate) {
  SESSION_KEYS.forEach((key) => localStorage.removeItem(key));
  navigate('/');
}

/**
 * Omadsiz o'lchovdan keyin: urinishlar qolgan bo'lsa qayta urinishni,
 * aks holda bosh sahifaga qaytishni rejalashtiradi.
 *   attempt  — joriy urinish raqami (0 dan)
 *   retry    — qayta urinishni boshlaydigan funksiya
 *   schedule — (fn, ms) => void; sahifa yopilganda bekor qilinadigan taymer
 * Qaytaradi: true — bu oxirgi urinish edi (bosh sahifaga qaytiladi).
 */
export function scheduleRetryOrHome({ attempt, retry, navigate, schedule }) {
  if (attempt + 1 < MAX_ATTEMPTS) {
    schedule(retry, RETRY_DELAY_MS);
    return false;
  }
  schedule(() => resetAndGoHome(navigate), RETRY_DELAY_MS);
  return true;
}

/** Xato holatidagi holat matni. */
export function failureStatus(errorText, attempt, final) {
  return final
    ? `${errorText}. Bosh sahifaga qaytilmoqda…`
    : `${errorText}. Qayta urinilmoqda (${attempt + 2}/${MAX_ATTEMPTS})…`;
}
