// Local files cannot import ES modules in many browsers. Use the same app,
// prebundled as a classic script, without attempting blocked local fetches.
const entry = document.createElement('script');
if (location.protocol === 'file:') entry.src = 'offline-app.js';
else { entry.type = 'module'; entry.src = 'app.js'; }
document.head.append(entry);
