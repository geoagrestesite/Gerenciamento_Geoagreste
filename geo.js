(()=>{
const root=document.documentElement,body=document.body,home=!!document.getElementById('home');
if(home)root.style.background='radial-gradient(ellipse at 70% 0,#17401f,#0b1f12 70%) fixed';
else{const s=getComputedStyle(body);root.style.background=s.backgroundImage!=='none'?s.backgroundImage:s.backgroundColor}
body.style.background='transparent';
const make=(p,z)=>{const c=document.createElement('canvas');c.style.cssText=`position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:${z}`;p.prepend(c);return c};
const list=[make(body,-1)],login=document.getElementById('loginScreen');
if(login){list.push(make(login,0));const b=login.querySelector('.login-box');if(b){b.style.position='relative';b.style.zIndex=1}}
const N=64,M=44,still=matchMedia('(prefers-reduced-motion: reduce)').matches;
const h=(x,y,t)=>Math.sin(x*5+t)*Math.cos(y*4-t*.7)+.6*Math.sin((x+y)*7-t*.5)+.5*Math.cos(Math.hypot(x-.7,y-.4)*13-t);
function draw(ms){
 const t=ms/4000,W=innerWidth,H=innerHeight,v=[];
 for(let j=0;j<=M;j++){v[j]=[];for(let i=0;i<=N;i++)v[j][i]=h(i/N,j/M,t)}
 for(const c of list){
  if(!c.offsetParent&&c.parentNode!==body)continue;
  c.width=W;c.height=H;const g=c.getContext('2d');
  for(let n=0;n<13;n++){
   const L=-1.8+n*.3;g.beginPath();
   const P=(x,y)=>{const d=y/M,s=.9+d*.7;return[W/2+(x/N-.5)*W*1.15*s,d*H*1.25-H*.08-L*34*s]};
   for(let j=0;j<M;j++)for(let i=0;i<N;i++){
    const a=v[j][i]-L,b=v[j][i+1]-L,d=v[j+1][i+1]-L,e=v[j+1][i]-L,p=[];
    if(a*b<0)p.push(P(i+a/(a-b),j));if(b*d<0)p.push(P(i+1,j+b/(b-d)));
    if(e*d<0)p.push(P(i+e/(e-d),j+1));if(a*e<0)p.push(P(i,j+a/(a-e)));
    for(let k=0;k+1<p.length;k+=2){g.moveTo(...p[k]);g.lineTo(...p[k+1])}
   }
   g.strokeStyle=`rgba(154,217,59,${.07+n*.022})`;g.lineWidth=n%4==3?1.8:1;g.stroke();
  }
 }
}
let last=-99;const loop=ms=>{if(ms-last>50&&!document.hidden){last=ms;draw(ms)}requestAnimationFrame(loop)};
still?draw(0):requestAnimationFrame(loop);
})();
