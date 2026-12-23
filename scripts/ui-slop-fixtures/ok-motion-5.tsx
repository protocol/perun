export const go = (el: HTMLElement) => {
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
};
