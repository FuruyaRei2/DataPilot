const $ = id => document.getElementById(id);
const money = n => '¥' + Number(n).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
function el(tag, text) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  return item;
}
async function api(name, method='GET', data) {
  const res = await fetch('/api/'+name,{method,headers:{'X-DataPilot':'1','Content-Type':'application/json'},body:JSON.stringify(data)});
  const result = await res.json();
  if (!res.ok) throw new Error(typeof result.detail==='string'?result.detail:'请求失败，请检查输入');
  return result;
}
async function overview() {
  const {months,regions} = await api('overview');
  $('status').textContent='已连接';
  if (!months.length) { $('period').textContent='暂无已支付订单'; return; }
  $('period').textContent=months[0].label+' — '+months.at(-1).label;
  const total=months.reduce((s,x)=>s+Math.round(Number(x.sales)*100),0)/100;
  const count=months.reduce((s,x)=>s+Number(x.orders),0);
  $('sales').textContent=money(total);
  $('orders').textContent=count.toLocaleString();
  $('ticket').textContent=money(total/count);
  const peak=Math.max(...months.map(x=>Number(x.sales)));
  for (const row of months) {
    const b=el('button'), bar=el('i');
    bar.style.height=(Number(row.sales)/(peak||1)*76)+'%';
    b.append(el('span',Math.round(row.sales/10000)),bar,el('span',row.label.slice(5)+'月'));
    b.title=row.label+' · '+money(row.sales)+' · '+row.orders+' 单';
    b.onclick=b.onfocus=b.onmouseenter=()=>{
      $('months').querySelector('.active')?.classList.remove('active');
      b.classList.add('active'); $('point').textContent=b.title;
    };
    $('months').append(b);
    if (Number(row.sales)===peak) b.click();
  }
  for (const row of regions.slice(0,5)) {
    const line=el('div'), bar=el('meter');
    bar.max=Number(regions[0].sales)||1; bar.value=Number(row.sales);
    line.append(el('span',row.label),bar,el('span',money(row.sales)));
    $('regions').append(line);
  }
}
function render(item) {
  const card=el('div'); card.className='chat';
  card.append(el('strong',item.question),el('p',item.answer.replaceAll('**','')));
  const details=el('details');
  details.append(el('summary',item.mode+' · 执行路径与 SQL'),el('p',item.steps.join(' → ')));
  if (item.hits.length) details.append(el('p','命中知识：'+item.hits.join('、')));
  for (const result of item.results) {
    details.append(el('pre',result.sql));
    if (!result.rows.length) {details.append(el('p','无匹配数据'));continue;}
    const box=el('div'), table=el('table'), fields=Object.keys(result.rows[0]);
    box.className='scroll';
    const head=table.insertRow();
    fields.forEach(k=>head.append(el('th',k)));
    for (const row of result.rows) {
      const tr=table.insertRow();
      fields.forEach(k=>tr.append(el('td',row[k]??'—')));
    }
    box.append(table);details.append(box);
    if (result.truncated) details.append(el('small','仅显示前 100 行'));
  }
  card.append(details);$('history').append(card);
  if ($('history').children.length>5) $('history').firstChild.remove();
}
function busy(flag) {
  for (const id of ['send','mode','clear','question']) $(id).disabled=flag;
}
document.querySelectorAll('#examples button').forEach(b=>b.onclick=()=>{
  $('question').value=b.textContent;$('question').focus();
});
document.querySelector('form').onsubmit=async event=>{
  event.preventDefault();
  const question=$('question').value.trim();
  if (!question) return;
  busy(true);$('feedback').textContent='正在分析…';
  try {
    const item=await api('chat','POST',{question,mode:$('mode').value});
    render(item);$('question').value='';$('feedback').textContent='';
    $('history').lastChild.scrollIntoView({behavior:'smooth',block:'nearest'});
  } catch(e) { $('feedback').textContent=e.message; }
  finally {busy(false);$('question').focus();}
};
$('clear').onclick=async()=>{
  busy(true);
  try {await api('history','DELETE');$('history').replaceChildren();$('feedback').textContent='会话已清空';}
  catch(e){$('feedback').textContent=e.message;}
  finally {busy(false);}
};
busy(true);
api('history').then(items=>items.forEach(render)).catch(e=>$('feedback').textContent=e.message).finally(()=>busy(false));
overview().catch(e=>{$('status').textContent='连接失败';$('feedback').textContent=e.message;});
