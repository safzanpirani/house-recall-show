// desk.js asks its server through fetch. Here a worker answers with the same Python code.
const house = new Worker('/worker.js', {type:'module'});
const failed = () => Error('The demo could not start. Reload the page or watch the film.');
window.fetch = (path, options = {}) => new Promise((resolve, reject) => {
  house.onmessage = ({data}) => {
    if (data.error) { console.error(data.error); return reject(failed()); }
    const {status, type, filename, body} = data.reply;
    const headers = {'Content-Type': type};
    if (filename) headers['Content-Disposition'] = `attachment; filename="${filename}"`;
    resolve(new Response(body, {status, headers}));
  };
  house.onerror = () => reject(failed());
  house.postMessage({path, body: options.body || '{}'});
});
