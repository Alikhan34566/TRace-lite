/** Плеер шагов: какой сейчас шаг, фаза и пауза. Ничего не рисует и сам на часы не смотрит, поэтому проверяется без браузера. */
/** Все длительности «Показать путь», мс. arrive входит в hold; spread: насколько позже первой стартует последняя точка общего шага. */
export const TIMES = { dim: 200, run: 700, arrive: 150, hold: 800, spread: 200 };
const LONGEST_FRAME = 100; // мс: вкладку свернули и вернули, продолжаем с того же места, а не с конца

/** Фазы: lead (лишнее гаснет), затем у каждого шага run (точка бежит) и hold (подпись стоит), в конце end. */
export function createPlayer(count, { dim, run, hold }) {
  const lasts = { lead: dim, run, hold }, state = { step: 1, phase: "lead", progress: 0, playing: true };
  let at = 0; // мс от начала фазы. Долю не копим: погрешность дробей сдвигала бы конец фазы на кадр
  const set = (step, phase, progress, playing) => {
    Object.assign(state, { step, phase, progress, playing });
    at = progress ? lasts[phase] ?? 0 : 0;
  };

  function finishPhase() {
    if (state.phase === "lead") set(1, "run", 0, true);
    else if (state.phase === "run") set(state.step, "hold", 0, true);
    else if (state.step < count) set(state.step + 1, "run", 0, true);
    else set(count, "end", 1, false);
  }

  return {
    state,
    /** ms — сколько прошло с прошлого кадра. Остаток переходит в следующую фазу, иначе показ растянулся бы. */
    tick(ms) {
      let left = Math.min(ms, LONGEST_FRAME);
      while (state.playing) {
        const need = lasts[state.phase] - at;
        if (left < need) {
          at += left;
          state.progress = at / lasts[state.phase];
          return;
        }
        left -= need;
        finishPhase();
      }
    },
    toggle() {
      if (state.phase === "end") set(1, "lead", 0, true);
      else state.playing = !state.playing;
    },
    /** После последнего готового шага — конец: там вывод «деньги вернулись». */
    next() {
      if (state.step === count && state.phase !== "run") set(count, "end", 1, false);
      else set(Math.min(count, state.step + 1), "hold", 1, false);
    },
    back() { set(Math.max(1, state.step - 1), "hold", 1, false); },
  };
}
