/**
 * Vendored copy of upstream p-defer@3.0.0 (MIT), do not edit.
 */
module.exports = () => { const d = {}; d.promise = new Promise((a, b) => { d.resolve = a; d.reject = b; }); return d; };
