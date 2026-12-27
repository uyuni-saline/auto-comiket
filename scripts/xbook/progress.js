'use strict';
const $=id=>document.getElementById(id), data=JSON.parse($('data').textContent);
$('data').remove();
const {rows,pics,icons}=data, services=Object.keys(icons);
const labels=['未标记','橙色','品红色','黄色','绿色','天蓝色','紫色','蓝色','亮绿色','红色'];
const palette=['#b5c1c8','#F19857','#EB40F7','#FEF64E','#4FB157','#4BB3F9','#935898','#001DF6','#72F94A','#EC381E'];
const dates=['','12/29 火','12/30 水','12/31 木'];
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const norm=s=>s.normalize('NFKC').toLowerCase().replaceAll('东','東').replace(/[\s\-‐－]/g,'');
const valid=url=>/^https?:\/\/[^\s]+$/i.test(url);
const anchor=(url,html)=>'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+html+'</a>';
const link=(url,text)=>valid(url)?anchor(url,esc(text)+' ↗'):'';
const swatch=i=>'<span class="dot" style="--c:'+palette[i]+';--fg:'+([6,7,9].includes(i)?'white':'#102632')+'"></span>';
const tag=(name,cls='')=>'<span class="tag '+cls+'">'+esc(name)+'</span>';
function platforms(r){
 return '<div class="links">'+services.map((label,k)=>{
  const url=r.links[k],html='<img title="'+label+(valid(url)?'':'（无链接）')+'" alt="'+label+'" src="'+icons[label]+'">';
  return valid(url)?anchor(url,html):'<span>'+html+'</span>';
 }).join('')+'</div>';
}
function prepare(r,i){
 r.i=i;
 r.c=Number(r.color.split('-')[1])||0;
 r.gallery=[];
 if(pics[r.wc])r.gallery.push({kind:'场刊',img:r.wc,name:r.name});
 r.books=r.photos.filter(p=>p.kind!=='回收');
 r.aux=r.books.length-r.main;
 r.gallery.push(...r.books);
 r.shop=[];
 for(const p of r.products){
  if(!p.img)continue;
  let g=r.shop.find(g=>g.img===p.img);
  if(!g){g={kind:'封面',img:p.img,file:p.file,name:p.title,items:[]};r.shop.push(g);r.gallery.push(g)}
  g.items.push(p);
 }
 r.posts=[...new Set(r.books.flatMap(p=>[p.post,...p.other]).filter(valid))];
 r.confirm=r.books.some(z=>z.check==='摊位差异已确认');
 r.review=r.books.some(z=>['参展日不同','摊位不一致'].includes(z.check));
 r.bin=r.photos.filter(z=>z.kind==='回收');
 r.search=norm([r.name,r.wc,r.note,r.circle,r.author,...r.links,labels[r.c],dates[r.day],r.day+'日目',
  ...r.photos.flatMap(z=>[z.name,z.booth,z.post]),...r.products.flatMap(p=>[p.id,p.title])].join(' '));
}
function shot(r,z){
 const k=r.gallery.indexOf(z),kind=z.kind;
 return '<button class="shot '+(kind==='场刊'?'cut':'')+'" data-show="'+k+'" title="'+esc(kind+' · '+z.name)+'"><img loading="lazy" data-src="'+esc(z.img)+'" alt="'+esc(kind)+'">'+
 (kind==='辅助'?'<i>辅</i>':'')+'</button>';
}
function strip(r,items,limit){
 return '<div class="shots">'+items.slice(0,limit).map(z=>shot(r,z)).join('')+
 (items.length>limit?'<button class="more" data-show="'+r.gallery.indexOf(items[limit])+'">+'+(items.length-limit)+'</button>':'')+'</div>';
}
function row(r){
 const flagged=[r.warnings.length?'跨日 '+r.warnings.length:'',r.review?'待复核':'',r.confirm?'已确认':'',r.bin.length?'错日回收':''].filter(Boolean);
 const num=r.products.length,first=r.books[0]||r.gallery[0];
 return '<tr data-row="'+r.i+'"><td><b class="booth">'+esc(r.booth)+'</b><div class="color">'+swatch(r.c)+labels[r.c]+'</div></td>'+
 '<td>'+(pics[r.wc]?shot(r,r.gallery[0]):'暂无')+'</td><td><div class="name">'+esc(r.circle)+'</div><div class="author">'+esc(r.author)+'</div>'+
 '<div class="tagset"><button class="copy" title="'+esc(r.name)+'">复制文件名</button><button class="more" data-show="'+r.gallery.indexOf(first)+'">详情</button>'+
 flagged.map(f=>'<button class="tag '+(f==='已确认'?'ok':'warn')+'" data-info="1">'+f+'</button>').join('')+'</div></td>'+
 '<td><div class="state '+(r.main?'y':'n')+'">'+(r.main?'已收集':'缺主要')+'</div><small>'+(r.books.length?'主 '+r.main+' · 辅 '+r.aux:esc(r.access))+'</small></td>'+
 '<td>'+(r.books.length?'<div class="sub">'+(r.posts.length?link(r.posts[0],'品书原帖')+(r.posts.length>1?' 等 '+r.posts.length+' 帖':''):'本地补录')+'</div>'+strip(r,r.books,3):'<small>暂无品书</small>')+'</td>'+
 '<td>'+(num?'<button class="more" data-info="shop">'+num+' 件 · '+r.shop.length+' 张封面</button>'+strip(r,r.shop,2):'<small>—</small>')+'</td>'+
 '<td>'+platforms(r)+'<div class="memo">'+esc(r.note)+'</div></td></tr>';
}
const flags={'全部项目':()=>true,'跨日同名':r=>r.warnings.length,'待复核':r=>r.review,'摊位差异已确认':r=>r.confirm,
 '错日回收':r=>r.bin.length,'未检出摊位号':r=>r.books.some(z=>z.check==='未检出摊位号'),
 '多日品书':r=>r.books.some(z=>z.check==='同图多日含目标日'),'含辅助图':r=>r.aux,'仅有辅助图':r=>!r.main&&r.aux,
 '有 Melonbooks 商品':r=>r.products.length,'无本地封面':r=>r.products.some(p=>!p.img),'X 未读或受限':r=>r.access!=='已读取'};
rows.forEach(prepare);
$('list').innerHTML=rows.map(row).join('');
const trs=[...$('list').children];
function hydrate(el){for(const im of el.querySelectorAll('img[data-src]')){im.src=pics[im.dataset.src];im.removeAttribute('data-src')}}
hydrate($('list'));
$('stamp').textContent='生成于 '+data.time;
$('source').textContent='数据来源　'+data.source+'　·　C109 场刊、X 品书归档、Melonbooks CSV 与书签巡查。商品按社团关联，跨日同名仅供核对。';
const scopes=[r=>r.current,r=>!r.current,()=>true];
[...$('scope').options].forEach((o,i)=>o.textContent+=' · '+rows.filter(scopes[i]).length);
const available=[...new Set(rows.map(r=>r.c))].sort((a,b)=>(a||10)-(b||10));
let colors=new Set(available),day=0,status=0,visible=[];
function count(arr){const n=arr.length,d=arr.filter(r=>r.main).length;return {n,d,m:n-d,p:(n?100*d/n:0).toFixed(1)+'%'}}
function card(arr,i){
 const {n,d,m,p}=count(arr);
 const number='<span class="fig">'+d+' <em>/ '+n+'</em></span>';
 return i?'<button class="card day" aria-pressed="'+(day===i)+'" data-day="'+i+'"><div class="line"><b>'+i+'日目</b><small>'+dates[i]+'</small></div><div class="line">'+number+'<small>缺 '+m+' 摊</small></div><div class="track"><i style="width:'+p+'"></i></div><div class="teal">'+p+'</div></button>':
 '<div class="card overall"><div class="ring" style="--ratio:'+p+'"><strong>'+p+'</strong></div><div><small>'+(day?day+'日目':'全部日期')+' · 收集进度</small><div>'+number+'</div><small>仍缺 '+m+' 个摊位</small></div></div>';
}
function render(){
 const scope=rows.filter(scopes[$('scope').selectedIndex]),f=$('flag').value||'全部项目',h=$('hall').value;
 const words=$('q').value.trim().split(/\s+/).map(norm);
 const base=scope.filter(r=>(!h||r.hall===h)&&words.every(w=>r.search.includes(w)));
 const inDay=r=>!day||r.day===day;
 const colored=r=>colors.has(r.c);
 const context=base.filter(r=>colored(r)&&inDay(r));
 $('flag').innerHTML=Object.entries(flags).map(([k,test])=>'<option value="'+k+'">'+k+' · '+context.filter(test).length+'</option>').join('');
 $('flag').value=f;
 const matched=base.filter(flags[f]), byDay=matched.filter(inDay),all=matched.filter(colored),chosen=all.filter(inDay);
 const {n,d,m}=count(chosen);
 $('progress').innerHTML=card(chosen,0)+[1,2,3].map(i=>card(all.filter(r=>r.day===i),i)).join('');
 $('states').innerHTML=['全部 '+n,'缺主要 '+m,'已收集 '+d].map((v,i)=>'<button data-state="'+i+'" aria-pressed="'+(i===status)+'">'+v+'</button>').join('');
 const opts=available.filter(i=>scope.some(r=>r.c===i));
 $('colors').innerHTML=opts.map(i=>{
  const c=count(byDay.filter(r=>r.c===i));
  return '<button class="chip" data-color="'+i+'" aria-pressed="'+colors.has(i)+'">'+swatch(i)+(i?i+' · ':'')+labels[i]+' <b>'+c.d+'/'+c.n+'</b></button>';
 }).join('');
 $('toggle').textContent=opts.every(i=>colors.has(i))?'全不选':'全选';
 visible=chosen.filter(r=>!status||(status===1?!r.main:r.main));
 const show=new Set(visible);
 rows.forEach((r,i)=>trs[i].hidden=!show.has(r));
 $('total').textContent='显示 '+visible.length+' 个摊位　·　主要 '+visible.reduce((n,r)=>n+r.main,0)+' 张　·　辅助 '+visible.reduce((n,r)=>n+r.aux,0)+' 张';
 $('empty').hidden=visible.length>0;
 $('export').disabled=!visible.length;
}
$('progress').onclick=e=>{const k=+e.target.closest('[data-day]')?.dataset.day;if(k){day=day===k?0:k;render()}};
$('states').onclick=e=>{if(e.target.dataset.state!=null){status=+e.target.dataset.state;render()}};
$('colors').onclick=e=>{const b=e.target.closest('button');if(b){const c=+b.dataset.color;colors.has(c)?colors.delete(c):colors.add(c);render()}};
$('toggle').onclick=()=>{colors=new Set($('toggle').textContent==='全选'?available:[]);render()};
$('q').oninput=$('hall').onchange=$('flag').onchange=render;
$('scope').onchange=()=>{colors=new Set(available);render()};
$('reset').onclick=$('clear').onclick=()=>{day=status=0;colors=new Set(available);$('scope').selectedIndex=0;$('q').value=$('hall').value=$('flag').value='';render()};
$('screen').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen();
document.onfullscreenchange=()=>$('screen').textContent=document.fullscreenElement?'退出全屏':'全屏';
$('screen').hidden=!document.fullscreenEnabled;
async function copy(b,r){
 const filename=r.name.replace(/[<>:"/\\|?*\u0000-\u001f]/g,'_').replace(/[. ]+$/,'');
 try{await navigator.clipboard.writeText(filename)}
 catch{
  const a=document.createElement('textarea');a.value=filename;a.style.position='fixed';document.body.append(a);a.select();
  const ok=document.execCommand('copy');a.remove();if(!ok){prompt('复制文件名',filename);return}
 }
 b.textContent='已复制';setTimeout(()=>b.textContent='复制文件名',1300);
}
$('export').onclick=()=>{
 const matrix=[['WCId','摊位','社团','作者','文件名','颜色','状态','主要','辅助','品书原帖','Melonbooks 商品','备注','跨日同名',...services],
 ...visible.map(r=>[r.wc,r.booth,r.circle,r.author,r.name,labels[r.c],r.main?'已收集':'缺主要',r.main,r.aux,r.posts.join(' | '),r.products.map(z=>z.url).join(' | '),r.note,r.warnings.map(z=>z[0]).join(' | '),...r.links])];
 const t=matrix.map(a=>a.map(v=>String(v).replace(/[\r\n\t]/g,' ').replace(/^([=+@-])/,"'$1")).join('\t')).join('\r\n');
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\uFEFF',t],{type:'text/tab-separated-values'}));a.download='C109_筛选结果.tsv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
};
let current,pos;
function inspect(k){
 const r=current,N=r.gallery.length;
 pos=N?(k+N)%N:0;
 const z=r.gallery[pos];
 $('canvas').classList.remove('zoom');$('zoom').textContent='放大';
 $('canvas').innerHTML=z?'<img alt="'+esc(z.name)+'">':'暂无预览';
 if(z)$('canvas').firstChild.src=pics[z.img];
 $('counter').textContent=z?z.kind+' '+(pos+1)+' / '+N:'';
 $('original').hidden=!z?.file;
 $('original').href=z?.file||'';
 for(const id of ['back','next'])$(id).disabled=N<2;
 $('zoom').disabled=!z;
 $('focus').innerHTML=!z?'':z.kind==='场刊'?tag('场刊')+' '+link(r.links[0],'社团详情'):
 z.items?z.items.map(product).join(''):
 tag(z.kind,'ok')+' '+tag(z.check)+'<p>'+esc(z.name)+'</p><p>'+esc(z.date||'日期未检出')+'<br>'+esc(z.booth||'摊位号未检出')+'</p>'+esc(z.note)+'<div>'+([z.post,...z.other].filter(valid).map((u,i)=>link(u,i?'归并原帖':'查看原帖')).join('　')||'本地补录')+'</div>';
 for(const el of $('panel').querySelectorAll('[data-show]'))el.classList.toggle('selected',+el.dataset.show===pos);
 $('panel').scrollTop=0;
}
function product(p){
 return '<div class="prod">'+(link(p.url,p.title)||esc(p.title))+'<div class="sub">'+esc([p.date,...p.sources].join(' · '))+(p.img?'':' · 无本地封面')+'</div></div>';
}
function openDetail(r,k,info){
 current=r;
 $('heading').textContent=r.name;
 $('panel').innerHTML='<div id="focus"></div>'+strip(r,r.gallery,Infinity)+
 '<section id="info">'+r.warnings.map(([s,u])=>'<div class="notice warn"><b>跨日同名</b>'+link(u,s)+'</div>').join('')+
 r.bin.map(z=>'<div class="notice warn"><b>错日回收 · 不计入进度</b><p>'+esc(z.note)+'</p>'+link(z.post,'原帖')+anchor(z.file,'本地回收图 ↗')+'</div>').join('')+
 r.books.filter(z=>z.check==='摊位差异已确认'||z.check==='摊位不一致').map(z=>'<p>'+tag(z.check)+' '+esc(z.note)+'</p>').join('')+'</section>'+
 '<h3>品书 · 主要 '+r.main+' / 辅助 '+r.aux+'</h3>'+r.posts.map((u,i)=>link(u,'原帖 '+(i+1))).join('　')+
 '<p>'+esc(r.access)+'　'+esc(r.checked)+'</p>'+platforms(r)+'<p>'+esc(r.note)+'</p>'+
 '<h3 id="shop">Melonbooks · '+r.products.length+' 件商品</h3>'+r.products.map(product).join('');
 hydrate($('panel'));$('detail').showModal();inspect(k<0?0:k);
 if(info)$(info==='shop'?'shop':'info').scrollIntoView({block:'start'});
}
$('list').onclick=e=>{
 const b=e.target.closest('button');if(!b)return;
 const r=rows[+b.closest('tr').dataset.row];
 if(b.classList.contains('copy'))return copy(b,r);
 const info=b.dataset.info;
 openDetail(r,info?r.gallery.indexOf(info==='shop'?r.shop[0]:r.books[0]):+b.dataset.show,info);
};
$('panel').onclick=e=>{const b=e.target.closest('[data-show]');if(b)inspect(+b.dataset.show)};
$('back').onclick=()=>inspect(pos-1);$('next').onclick=()=>inspect(pos+1);
$('canvas').onclick=$('zoom').onclick=()=>$('zoom').textContent=$('canvas').classList.toggle('zoom')?'适应':'放大';
$('close').onclick=()=>$('detail').close();
$('detail').onclick=e=>{if(e.target===$('detail'))$('detail').close()};
$('detail').onkeydown=e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();inspect(pos+(e.key==='ArrowRight'?1:-1))}};
render();
