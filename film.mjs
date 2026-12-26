// Use the captured browser states from smoke.mjs. Camera and captions are editorial.
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {readFile} from 'node:fs/promises';
const {chromium} = await import(process.env.PLAYWRIGHT || 'playwright-core');
const fps=24;
// image, seconds, focal point, crop width, caption, optional final pointer position
const beats=[
  ['before', 3.5, 887,177,610, 'The north lift just broke. Who needs a call?', [1093,161]],
  ['recall', 3, 320,255,640, 'Three of twelve guests have bad directions.'],
  ['recall', 3.5, 879,340,635, 'Nila needs step-free access at seven.'],
  ['ben', 3, 875,360,640, 'Same arrival, same door. Ben uses stairs.'],
  ['kit', 3.5, 875,385,645, 'Kit switched earlier. The old ticket is obsolete.'],
  ['agents', 4, 875,349,626, 'Astra saves a step-free fallback in Meko.'],
  ['agents', 4.5, 875,422,622, 'Sol reads that memory and drafts directions.'],
  ['recall', 3.5, 875,359,640, 'Mira approves the west ramp for Nila.', [923,423]],
  ['revised', 3, 875,512,640, 'The revised ticket keeps both agents’ evidence.'],
  ['trace', 4, 875,170,650, 'The box office used the venue access sheet.'],
  ['trace', 4, 875,418,635, 'The access desk read Mira’s closure from memory.'],
  ['resume', 3, 324,238,648, 'After a reload, only two repairs remain.'],
  ['clear', 3, 880,615,640, 'Both are fixed. Now Pia asks for the lift.'],
  ['learned', 4, 875,360,653, 'The box office already knows. Pia gets the ramp.'],
  ['audit', 3.5, 311,737,622, 'The desk saves and verifies the audit file.'],
  ['learned', 4, 297,157,590, 'Full history or shared state? Both scored 5/5.'],
  ['learned', 4, 301,157,602, 'Shared state used 13.4% fewer model tokens.'],
];
const total = beats.reduce((n,b)=>n+b[1]*fps,0);
const runs=JSON.parse(await readFile('cloud-results.json','utf8'));
const totals=['history','shared'].map(arm=>runs.filter(r=>r.arm===arm).reduce((s,r)=>s+r.usage.total,0));
const browser=await chromium.launch({executablePath:process.env.CHROME});
const proc=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-framerate',String(fps),'-i','pipe:0',
  '-filter_complex','[0:v]format=yuv420p,split=2[master][small];[small]scale=640:360:flags=lanczos[phone]',
  '-map','[master]','-c:v','libx264','-threads','3','-preset','veryfast','-crf','16','-movflags','+faststart','house-recall.mp4',
  '-map','[phone]','-c:v','libx264','-threads','2','-preset','fast','-crf','19','-maxrate','730k','-bufsize','900k','-movflags','+faststart','house-recall-phone.mp4'],{stdio:['pipe','ignore','inherit']});
const exit=once(proc,'exit');
try {
  const frames={};
  for(const [key] of beats) if(!frames[key]) frames[key]=(await readFile('.cache/cloud/'+key+'.png')).toString('base64');
  const page=await browser.newPage();
  await page.evaluate(async ({frames,beats,total,fps,totals})=>{
    const canvas=document.createElement('canvas');
    canvas.width=1280; canvas.height=720;
    const ctx=canvas.getContext('2d',{alpha:false});
    const images={};
    for(const [key,data] of Object.entries(frames)){
      const img=new Image(); img.src='data:image/png;base64,'+data; await img.decode(); images[key]=img;
    }
    const smooth=x=>{x=Math.min(1,Math.max(x,0));return x*x*(3-2*x)};
    const mix=(a,b,p)=>a+(b-a)*p;
    const camera=(b,u)=>{
      const w=b[4]*(1.025-.035*u), h=w*584/1280;
      return [Math.max(0,Math.min(1200-w,b[2]-w/2)),Math.max(0,Math.min(820-h,b[3]-h/2)),w,h];
    };
    window.frame=(i,j,n)=>{
      const b=beats[i], [key,sec,,,width,caption,click]=b;
      const u=j/(sec*fps), pan=smooth(j/17), img=images[key];
      const same=i>0 && beats[i-1][0]===key;
      const cam=camera(b,u), last=camera(beats[Math.max(0,i-1)],1);
      const [x,y,w,h]=cam.map((v,k)=>same?mix(last[k],v,pan):v);
      ctx.drawImage(img,x,y,w,h,0,0,1280,584);
      if(i===beats.length-1){
        ctx.fillStyle='#f7f4ee';ctx.fillRect(0,0,1280,584);
        ctx.fillStyle='#242b26';ctx.font='bold 46px Noto Sans';
        ctx.fillText('Model tokens across five tasks',76,105);
        for(const [k,count] of totals.entries()){
          const y=210+165*k;
          ctx.font='36px Noto Sans';ctx.fillStyle='#242b26';
          ctx.fillText(k?'Shared ticket state':'Full handoff history',76,y);
          const number=count.toLocaleString('en-US');
          ctx.fillText(number,1204-ctx.measureText(number).width,y);
          ctx.fillStyle=k?'#18654d':'#827b6e';
          ctx.fillRect(76,y+25,1128*count/totals[0]*smooth((j-6*k)/22),55);
        }
      }
      if(click && u>.45){
        const s=smooth((u-.45)/.45), pulse=smooth((u-.9)/.1);
        ctx.save();ctx.translate((click[0]-x)*1280/w+120*(1-s),(click[1]-y)*584/h+98*(1-s));
        ctx.globalAlpha=smooth((u-.45)/.1);ctx.fillStyle='#fff';ctx.strokeStyle='#202620';ctx.lineWidth=3;
        const pointer=new Path2D('M0 0 L4 34 L12 26 L20 42 L27 38 L18 23 L30 21 Z');ctx.fill(pointer);ctx.stroke(pointer);
        if(pulse){ctx.beginPath();ctx.arc(0,0,8+28*pulse,0,Math.PI*2);ctx.strokeStyle='#ee7557';ctx.stroke()}
        ctx.restore();
      }
      ctx.fillStyle='#1f2924';ctx.fillRect(0,584,1280,136);
      ctx.fillStyle='#fffdf4';ctx.font='600 39px Noto Sans';
      const size=Math.min(39,39*1170/ctx.measureText(caption).width);ctx.font='600 '+size+'px Noto Sans';
      ctx.fillText(caption,48,645+8*(1-smooth(j/8)));
      ctx.font='23px Noto Sans';ctx.fillStyle='#ced4ca';
      ctx.fillText('House Recall    /    Meko Cloud',48,692);
      const note=i>=beats.length-2?'Ten fresh calls · Five paired tasks':i<5?'Recorded AI intake':'Lantern Theatre';
      ctx.fillText(note,1232-ctx.measureText(note).width,692);
      ctx.fillStyle='#e37557';ctx.fillRect(0,714,1280*(n+1)/total,6);
      return canvas.toDataURL('image/jpeg',.96).split(',')[1];
    };
  },{frames,beats,total,fps,totals});
  let n=0;
  for(const [i,b] of beats.entries()) {
    for(let j=0;j<b[1]*fps;j++) {
      const frame=await page.evaluate(args=>window.frame(...args),[i,j,n++]);
      if(!proc.stdin.write(Buffer.from(frame,'base64'))) await once(proc.stdin,'drain');
    }
    console.log(i+1,'/',beats.length,b[0]);
  }
} finally {
  proc.stdin.end();
  await browser.close();
}
if((await exit)[0]!==0) throw Error('Video encode failed');
