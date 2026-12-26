// Browser evidence from the served, unmodified product. No direct state injection.
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import assert from 'node:assert/strict';
const {chromium} = await import(process.env.PLAYWRIGHT || 'playwright-core');
const stage = process.argv[2] || 'local';
const cloud = stage !== 'local';
assert.ok(['local','open','finish'].includes(stage));
if (cloud) assert.ok(process.env.MEKO_CONFIG && process.env.HOUSE_SHOW);
const show = cloud ? process.env.HOUSE_SHOW : 'test-'+randomUUID();
const folder = cloud ? '.cache/cloud' : '.cache';
const app = spawn('python3', ['app.py','--port','0','--show',show],
  {env:{...process.env,MEKO_CONFIG:cloud ? process.env.MEKO_CONFIG : ''},stdio:['ignore','pipe','inherit']});
async function capture() {
let browser;
try {
  const [line] = await Promise.race([once(app.stdout, 'data'),once(app,'exit').then(()=>{throw Error('Show failed to open')})]);
  if (cloud) assert.match(String(line), /Meko Cloud/);
  const url = String(line).match(/http:\/\/\S+/)[0];
  browser = await chromium.launch({executablePath: process.env.CHROME});
  const page = await browser.newPage({viewport:{width:1200,height:820}, reducedMotion:'reduce'});
  page.setDefaultTimeout(cloud ? 90000 : 5000);
  const errors=[];
  page.on('pageerror', e=>errors.push(String(e)));
  await mkdir(folder,{recursive:true});
  const shot = async name => {
    assert.equal(await page.locator('#error').textContent(),'');
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.screenshot({path:folder+'/'+name+'.png'});
  };
  await page.goto(url);
  const check = async selector => {
    await page.locator(selector+', #error:not(:empty)').first().waitFor({timeout:cloud?35000:5000});
    assert.equal(await page.locator('#error').textContent(),'');
  };
  await check('#closure, #repair');
  if(stage!=='finish'){
    assert.ok(await page.locator('#closure').isVisible(), 'Choose a new show');
    await shot('before');
    await page.click('#closure button');
    await check('#repair');
    assert.equal(await page.locator('#mode').textContent(), cloud ? 'Meko Cloud' : 'Local Meko stand-in');
  }
  if(stage==='open') return;
  assert.equal(await page.locator('.row .danger').count(),3);
  await shot('recall');
  if (cloud) {
    await page.click('#handoff summary');
    assert.equal(await page.locator('#handoff .event').count(), 2);
    await page.locator('#handoff').evaluate(el=>el.scrollIntoView({block:'center'}));
    await shot('agents');
    await page.click('#handoff summary');
    await page.evaluate(()=>window.scrollTo(0,0));
  }
  await page.click('[data-id="02"]');
  await shot('ben');
  await page.click('[data-id="04"]');
  await page.getByText(/later booking/).waitFor();
  await shot('kit');
  await page.click('[data-id="01"]');
  await page.click('#repair');
  await check('#next');
  await shot('revised');
  await page.click('#evidence summary');
  await page.locator('.event').last().scrollIntoViewIfNeeded();
  await shot('trace');
  await page.reload();
  await page.waitForSelector('#repair');
  assert.equal(await page.locator('.row .danger').count(),2);
  await shot('resume');
  for(const id of ['05','08']) {
    await page.click('[data-id="'+id+'"]');
    await page.click('#repair');
    await check('[data-id="'+id+'"] .good');
  }
  await page.getByText('All routes checked').waitFor();
  await shot('clear');
  await page.click('#late button');
  await check('[data-id="13"]');
  assert.equal(await page.locator('.route').textContent(),'West ramp');
  await shot('learned');
  const download = page.waitForEvent('download');
  await page.click('#audit');
  const file=await download;
  const audit=JSON.parse(await readFile(await file.path()));
  assert.equal(audit.tickets.filter(t=>t.status==='Revised').length,3);
  assert.equal(audit.tickets.at(-1).memory, audit.incident.memory);
  if (cloud) {
    const nila=audit.tickets[0];
    assert.equal(nila.advice,nila.handoff.message);
    assert.equal(nila.handoff.scout.memory,nila.handoff.memory);
    assert.notEqual(nila.handoff.model,nila.handoff.scout.model);
    assert.equal(nila.draft,nila.handoff.answer.note);
    await writeFile(folder+'/audit.json',await readFile(await file.path()));
  }
  await page.locator('#saved').scrollIntoViewIfNeeded();
  await shot('audit');
  await page.setViewportSize({width:390,height:844});
  await page.click('[data-id="01"]');
  assert.ok(await page.locator('#list h2').evaluate(el => el.offsetHeight < 45));
  await shot('phone');
  await page.fill('#late input[name=guest]', 'NewGuestAtTheDoor');
  await page.fill('#late input[name=time]', '21:00');
  await page.click('#late button');
  await page.getByRole('heading',{name:'NewGuestAtTheDoor'}).waitFor();
  assert.equal(await page.locator('.route').textContent(),'North lift');
  await shot('new-arrival');
  assert.deepEqual(errors,[]);
  console.log('12 parties, 3 revisions, 2 late bookings, verified audit:',file.suggestedFilename());
} finally {
  await browser?.close();
  app.kill();
}
}
await capture();
