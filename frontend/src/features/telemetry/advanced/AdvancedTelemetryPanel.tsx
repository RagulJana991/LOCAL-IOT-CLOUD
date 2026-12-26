import {useEffect,useMemo,useRef,useState} from 'react';
import ReactECharts from 'echarts-for-react';
import type {EChartsOption} from 'echarts';
import {buildChartOption,formatValue,type ChartMode,type ChartPreferences,type SeriesInput} from './chartOptions';
import {csvContent,deduplicate,numericSamples,stats,type SensorDescriptor,type TelemetryReading} from './analytics';
import './advancedTelemetry.css';

export interface AdvancedTelemetryPanelProps {
  /** The authoritative, currently selected time-range readings (history + real live events). */
  readings: readonly TelemetryReading[];
  sensors: readonly SensorDescriptor[];
  /** Connection state supplied by the existing telemetry hook, not inferred from data. */
  streamState?: 'connected'|'connecting'|'disconnected'|'unknown';
  /** Existing authorized server export must fetch the complete filter range. */
  onExportExcel?: (sensorCodes: string[]) => void | Promise<void>;
  onRefresh?: () => void | Promise<void>;
  timeRangeLabel?: string;
  /** Set true if history is still being fetched, or server returns a truncated range. */
  historyIncomplete?: boolean;
}
const COLORS=['#3b82f6','#0dacc9','#059669','#ed9a14','#8b5cf6','#e16d82'];
const DARK_COLORS=['#60a5fa','#22d3ee','#34d399','#fbbf24','#c4b5fd','#fb7185'];
const MODES: {id:ChartMode;label:string}[]=[{id:'line',label:'Line'},{id:'points',label:'Points'},{id:'area',label:'Area'},{id:'histogram',label:'Histogram'},{id:'bar',label:'Bar'},{id:'gauge',label:'Gauge'},{id:'box',label:'Box plot'}];
const stamp=(t:number)=>new Date(t).toLocaleString(undefined,{hour:'2-digit',minute:'2-digit',second:'2-digit',day:'2-digit',month:'short'});
const valueText=(value:number,unit?:string)=>formatValue(value)+(unit?' '+unit:'');
const download=(content:string,name:string)=>{
  const url=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8;'}));
  const a=document.createElement('a');a.href=url;a.download=name;a.click();
  window.setTimeout(()=>URL.revokeObjectURL(url),1000);
};

function ChartCard({input,prefs,overlay,onZoom,onFullscreen,isFullscreen}:{input:SeriesInput; prefs:ChartPreferences; overlay?:SeriesInput[]; onZoom:(zoom:{start:number;end:number})=>void; onFullscreen:()=>void; isFullscreen:boolean}) {
  const chart=useRef<ReactECharts>(null);
  const option:EChartsOption=useMemo(()=>buildChartOption(overlay??[input],prefs),[input,overlay,prefs]);
  const summary=useMemo(()=>stats(input.samples),[input.samples]);
  const chartTitle=overlay?'Same-unit comparison':input.sensor.name;
  const onEvents=useMemo(()=>({datazoom:(event:{start?:number;end?:number;batch?:{start?:number;end?:number}[]})=>{
    const z=event.batch?.[0]??event;
    if(typeof z.start==='number'&&typeof z.end==='number')onZoom({start:z.start,end:z.end});
  }}),[onZoom]);
  const exportPng=()=>{
    const instance=chart.current?.getEchartsInstance();
    if(!instance)return;
    const a=document.createElement('a');
    a.download=(overlay?'sensor-comparison':input.sensor.code.replace(/[^\w-]/g,'_'))+'.png';
    a.href=instance.getDataURL({type:'png',pixelRatio:2,backgroundColor:prefs.dark?'#101b2c':'#ffffff'});
    a.click();
  };
  return <article className={'at-card '+(isFullscreen?'at-fullscreen':'')} aria-label={chartTitle}>
    <div className="at-card-title"><div><span className="at-dot" style={{background:input.color}}/><h3>{chartTitle}</h3>{!overlay&&<small>{input.sensor.code}</small>}</div>
      <div className="at-card-actions"><button type="button" onClick={exportPng} disabled={!summary} title="Download chart PNG">PNG</button><button type="button" onClick={onFullscreen} aria-label={isFullscreen?'Exit expanded chart':'Expand chart'}>{isFullscreen?'Close':'⛶'}</button></div></div>
    {!overlay&&<><div className="at-value" style={{color:input.color}}>{summary?formatValue(summary.latest.value):'—'} <span>{input.sensor.unit}</span></div>
    <div className="at-card-meta">{summary?stamp(summary.latest.time):'No numeric reading in selected range'}{summary&&<span>{summary.count.toLocaleString()} samples</span>}</div>
    {summary&&<dl className="at-stats">
      {([['Min',summary.min],['Mean',summary.mean],['Max',summary.max],['Median',summary.median],['Std dev',summary.stddev]] as const).map(([name,value])=><div key={name}><dt>{name}</dt><dd>{valueText(value,input.sensor.unit)}</dd></div>)}
    </dl>}</>}
    {summary?<ReactECharts ref={chart} option={option} notMerge={true} lazyUpdate={false} onEvents={onEvents} style={{height:isFullscreen?'min(62vh, 650px)':overlay?350:280,width:'100%'}} opts={{renderer:'canvas'}}/>:
    <div className="at-empty"><span>No numeric data</span><small>Choose another time range or wait for a valid sensor reading.</small></div>}
    {prefs.mode==='histogram'&&summary&&<footer>{prefs.bins} requested bins · counts use every numeric reading; the final bin includes its upper edge.</footer>}
    {prefs.mode==='bar'&&<footer>{prefs.aggregation.toUpperCase()} per {prefs.intervalMs/60000} min · empty intervals omitted.</footer>}
    {prefs.mode==='box'&&<footer>Box: Q1–Q3 · center: median · whiskers: observed min/max.</footer>}
    {['line','area','points'].includes(prefs.mode)&&summary&&summary.count>2000&&<footer>Display reduced to preserve local extremes. Statistics and exports retain all loaded samples.</footer>}
  </article>;
}

export function AdvancedTelemetryPanel({readings,sensors,streamState='unknown',onExportExcel,onRefresh,timeRangeLabel='Selected time range',historyIncomplete=false}:AdvancedTelemetryPanelProps) {
  const [dark,setDark]=useState(true),[mode,setMode]=useState<ChartMode>('line');
  const [selected,setSelected]=useState<string[]|null>(null);
  const [bins,setBins]=useState(10),[interval,setInterval]=useState(60000),[aggregation,setAggregation]=useState<'mean'|'min'|'max'>('mean');
  const [markers,setMarkers]=useState(false),[average,setAverage]=useState(false),[thresholds,setThresholds]=useState(true),[lineWidth,setLineWidth]=useState(2);
  const [zoom,setZoom]=useState({start:0,end:100}),[syncZoom,setSyncZoom]=useState(true);
  const [individualZoom,setIndividualZoom]=useState<Record<string,{start:number;end:number}>>({});
  const [expanded,setExpanded]=useState<string|null>(null);
  const [compare,setCompare]=useState(false),[compareUnit,setCompareUnit]=useState('');
  const [exporting,setExporting]=useState(false),[error,setError]=useState('');
  useEffect(()=>{if(!expanded)return;const key=(e:KeyboardEvent)=>{if(e.key==='Escape')setExpanded(null);};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);},[expanded]);
  const raw=useMemo(()=>deduplicate(readings),[readings]);
  const groups=useMemo(()=>{
    const m=new Map<string,TelemetryReading[]>();
    for(const r of raw){const bucket=m.get(r.sensor_code)??[];if(!m.has(r.sensor_code))m.set(r.sensor_code,bucket);bucket.push(r);}
    const known=new Set(sensors.map(s=>s.code));
    const all=[...sensors,...[...m.keys()].filter(code=>!known.has(code)).map(code=>({code,name:code,unit:''}))];
    return all.map((sensor,i)=>({sensor,samples:numericSamples(m.get(sensor.code)??[]),color:(dark?DARK_COLORS:COLORS)[i%COLORS.length]}));
  },[raw,sensors,dark]);
  const shown=groups.filter(g=>selected===null||selected.includes(g.sensor.code));
  const displayedRaw=useMemo(()=>raw.filter(r=>selected===null||selected.includes(r.sensor_code)),[raw,selected]);
  const numericCount=shown.reduce((n,g)=>n+g.samples.length,0);
  const unitGroups=[...new Set(shown.filter(g=>g.samples.length&&g.sensor.unit).map(g=>g.sensor.unit!))].filter(unit=>shown.filter(g=>g.sensor.unit===unit&&g.samples.length).length>=2);
  const comparison=shown.filter(g=>g.sensor.unit===(unitGroups.includes(compareUnit)?compareUnit:unitGroups[0])&&g.samples.length);
  const timeline=['line','points','area','bar'].includes(mode);
  const domain=shown.reduce((r,g)=>g.samples.length?{min:Math.min(r.min,g.samples[0].time),max:Math.max(r.max,g.samples[g.samples.length-1].time)}:r,{min:Infinity,max:-Infinity});
  const timeDomain=Number.isFinite(domain.min)&&Number.isFinite(domain.max)?{min:domain.min===domain.max?domain.min-1000:domain.min,max:domain.min===domain.max?domain.max+1000:domain.max}:undefined;
  const prefs:ChartPreferences={mode,dark,bins,intervalMs:interval,aggregation,average:average&&['line','area'].includes(mode),markers,thresholds,lineWidth,timeDomain};
  const onZoom=(code:string,z:{start:number;end:number})=>{
    if(syncZoom)setZoom(old=>old.start===z.start&&old.end===z.end?old:z);
    else setIndividualZoom(old=>old[code]?.start===z.start&&old[code]?.end===z.end?old:{...old,[code]:z});
  };
  const toggle=(code:string)=>{
    const codes=selected??groups.map(g=>g.sensor.code);
    setSelected(codes.includes(code)?codes.filter(c=>c!==code):[...codes,code]);
  };
  const exportExcel=async()=>{
    if(!onExportExcel)return;
    setExporting(true);setError('');
    try{await onExportExcel(shown.map(g=>g.sensor.code));}catch(e){setError(e instanceof Error?e.message:'Excel export failed');}finally{setExporting(false);}
  };
  const activeCount=shown.length;
  const renderCard=(g:SeriesInput,overlay?:SeriesInput[])=>{
    const code=overlay?'__compare__':g.sensor.code;
    const p={...prefs,zoom:syncZoom?zoom:individualZoom[code]};
    return <ChartCard key={code} input={g} overlay={overlay} prefs={p} onZoom={z=>onZoom(code,z)} onFullscreen={()=>setExpanded(old=>old===code?null:code)} isFullscreen={expanded===code}/>;
  };
  return <section className={'at-panel '+(dark?'at-dark':'at-light')} aria-label="Advanced telemetry analytics">
    <header className="at-header"><div><div className="at-eyebrow">DEVICE ANALYTICS</div><h2>Telemetry overview</h2><p>{timeRangeLabel} · {activeCount} sensors · {numericCount.toLocaleString()} numeric samples</p></div>
      <div className="at-header-right"><span className={'at-status at-'+streamState}><i/> Stream: {streamState}</span><button type="button" onClick={()=>setDark(d=>!d)}>{dark?'Light mode':'Dark mode'}</button></div></header>
    <div className="at-toolbar"><div className="at-modes" role="group" aria-label="Chart type">{MODES.map(m=><button type="button" key={m.id} aria-pressed={mode===m.id} onClick={()=>setMode(m.id)} className={mode===m.id?'at-active':''}>{m.label}</button>)}</div>
      <div className="at-toolbar-actions">{onRefresh&&<button type="button" onClick={()=>void Promise.resolve().then(onRefresh).catch(e=>setError(String(e)))}>Refresh</button>}<button type="button" onClick={()=>{setZoom({start:0,end:100});setIndividualZoom({});}}>Reset zoom</button><button type="button" disabled={!displayedRaw.length} onClick={()=>download(csvContent(displayedRaw,sensors),'telemetry-loaded-readings.csv')}>Export loaded CSV</button>{onExportExcel&&<button type="button" className="at-primary" disabled={exporting||!activeCount} onClick={()=>void exportExcel()}>{exporting?'Exporting…':'Export Excel'}</button>}</div>
    </div>
    <div className="at-filters"><label>Sensors</label><button type="button" className={selected===null?'at-active':''} onClick={()=>setSelected(null)}>All ({groups.length})</button>{groups.map(g=><button type="button" key={g.sensor.code} aria-pressed={selected===null||selected.includes(g.sensor.code)} className={selected===null||selected.includes(g.sensor.code)?'at-chip at-checked':'at-chip'} onClick={()=>toggle(g.sensor.code)}><i style={{background:g.color}}/>{g.sensor.name}</button>)}</div>
    <div className="at-config">
      {mode==='histogram'&&<label>Bins <select value={bins} onChange={e=>setBins(+e.target.value)}>{[5,10,15,20,30,50].map(n=><option key={n}>{n}</option>)}</select></label>}
      {mode==='bar'&&<><label>Bucket <select value={interval} onChange={e=>setInterval(+e.target.value)}>{[[60000,'1 min'],[300000,'5 min'],[900000,'15 min'],[3600000,'1 hour'],[86400000,'1 day UTC']].map(([v,t])=><option value={v} key={v}>{t}</option>)}</select></label><label>Aggregation <select value={aggregation} onChange={e=>setAggregation(e.target.value as typeof aggregation)}><option value="mean">Average</option><option value="min">Minimum</option><option value="max">Maximum</option></select></label></>}
      {timeline&&<><label><input type="checkbox" checked={syncZoom} onChange={e=>setSyncZoom(e.target.checked)}/> Linked zoom</label><label><input type="checkbox" checked={thresholds} onChange={e=>setThresholds(e.target.checked)}/> Thresholds</label></>}
      {['line','area'].includes(mode)&&<><label><input type="checkbox" checked={markers} onChange={e=>setMarkers(e.target.checked)}/> Markers</label><label><input type="checkbox" checked={average} onChange={e=>setAverage(e.target.checked)}/> MA(10)</label><label>Line <select value={lineWidth} onChange={e=>setLineWidth(+e.target.value)}>{[1,2,3,4].map(n=><option key={n}>{n}</option>)}</select></label></>}
      {timeline&&unitGroups.length>0&&<><label><input type="checkbox" checked={compare} onChange={e=>setCompare(e.target.checked)}/> Compare same unit</label>{compare&&<select aria-label="Comparison unit" value={unitGroups.includes(compareUnit)?compareUnit:unitGroups[0]} onChange={e=>setCompareUnit(e.target.value)}>{unitGroups.map(u=><option key={u}>{u}</option>)}</select>}</>}
    </div>
    {historyIncomplete&&<div role="status" className="at-notice">History is loading or incomplete. Statistics and loaded CSV cover only the received rows; use the server Excel export for the full range.</div>}
    {error&&<div role="alert" className="at-notice">{error}</div>}
    {timeline&&compare&&comparison.length>=2&&renderCard(comparison[0],comparison)}
    <div className="at-grid">{shown.map(g=>renderCard(g))}</div>
    {!shown.length&&<div className="at-empty">Select at least one sensor to view its chart.</div>}
    {expanded&&<div className="at-backdrop" onClick={()=>setExpanded(null)}/>}
    <footer className="at-page-footer">Statistics use all loaded numeric readings, not the chart's reduced display. Stream connectivity is separate from data freshness. CSV keeps original timestamps and raw values.</footer>
  </section>;
}
export default AdvancedTelemetryPanel;
