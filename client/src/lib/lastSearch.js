// The last search's URL query (q, type, course, view), so the Search tab returns to it
// after a visit to the Library instead of an empty page.
let last = '';
const listeners = new Set();

export const getLastSearch = () => last;

export function setLastSearch(query) {
  last = query;
  listeners.forEach((fn) => fn(last));
}

export function onLastSearch(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
