/** Pure telemetry transformations. Raw data is never replaced by chart aggregates. */
export interface TelemetryReading {
  sensor_code: string;
  timestamp: string;
  value: number | string | boolean | null;
  raw_value?: number | string | boolean | null;
  event_id?: string | null;
}
export interface SensorDescriptor {
  code: string;
  name: string;
  unit?: string;
  min?: number;
  max?: number;
  lowerThreshold?: number;
  upperThreshold?: number;
}
export type Sample = { time: number; value: number; reading: TelemetryReading };
export type NumericStats = { count: number; min: number; max: number; mean: number; median: number; stddev: number; q1: number; q3: number; latest: Sample };
export type HistogramBin = { low: number; high: number; count: number };
export type TimeBucket = { time: number; value: number; count: number };

export function sampleTime(timestamp: string): number {
  // Backend stores UTC. Keep an explicit offset when it exists; treat only ISO naive timestamps as UTC.
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(timestamp)) return NaN;
  return Date.parse(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(timestamp) ? timestamp : timestamp + 'Z');
}
export function numericValue(value: TelemetryReading['value']): number | undefined {
  if (typeof value === 'number') return Number.isFinite(value) ? value : undefined;
  if (typeof value !== 'string' || !value.trim() || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())) return undefined;
  const n = Number(value);
  return Number.isFinite(n) ? n : undefined;
}
export function deduplicate(readings: readonly TelemetryReading[]): TelemetryReading[] {
  const seen = new Set<string>();
  return readings.filter(r => {
    const time = sampleTime(r.timestamp);
    const key = JSON.stringify(r.event_id
      ? [r.sensor_code, 'event', r.event_id]
      : [r.sensor_code, 'sample', Number.isFinite(time) ? time : r.timestamp, r.value, r.raw_value ?? r.value]);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
export function numericSamples(readings: readonly TelemetryReading[]): Sample[] {
  return readings.flatMap(reading => {
    const time = sampleTime(reading.timestamp);
    const value = numericValue(reading.value);
    return Number.isFinite(time) && value !== undefined ? [{time, value, reading}] : [];
  }).sort((a,b) => a.time - b.time);
}
export function percentile(sorted: readonly number[], p: number): number {
  if (!sorted.length) return NaN;
  const i = (sorted.length - 1) * Math.max(0, Math.min(1, p));
  const low = Math.floor(i), high = Math.ceil(i);
  return sorted[low] + (sorted[high] - sorted[low]) * (i - low);
}
export function stats(samples: readonly Sample[]): NumericStats | undefined {
  if (!samples.length) return undefined;
  let mean = 0, m2 = 0, count = 0;
  for (const p of samples) {
    count++;
    const delta = p.value - mean;
    mean += delta / count;
    m2 += delta * (p.value - mean);
  }
  const sorted = samples.map(x => x.value).sort((a,b) => a-b);
  const latest = samples.reduce((a,b) => b.time >= a.time ? b : a);
  return {count, min: sorted[0], max: sorted[sorted.length-1], mean, median: percentile(sorted,.5), stddev: Math.sqrt(Math.max(0,m2/count)), q1: percentile(sorted,.25), q3: percentile(sorted,.75), latest};
}
export function histogram(samples: readonly Sample[], requestedBins: number): HistogramBin[] {
  if (!samples.length) return [];
  let min = Infinity, max = -Infinity;
  for (const s of samples) { min = Math.min(min,s.value); max = Math.max(max,s.value); }
  if (min === max) return [{low:min,high:max,count:samples.length}];
  const bins = Math.max(1,Math.min(80,Math.floor(requestedBins) || 10));
  const step = (max-min)/bins;
  const result = Array.from({length:bins},(_,i)=>({low:min+i*step,high:i===bins-1?max:min+(i+1)*step,count:0}));
  for (const s of samples) result[Math.max(0,Math.min(bins-1,Math.floor((s.value-min)/step)))].count++;
  return result;
}
export function aggregate(samples: readonly Sample[], intervalMs: number, method: 'mean'|'min'|'max' = 'mean'): TimeBucket[] {
  if (!Number.isSafeInteger(intervalMs) || intervalMs <= 0) throw new Error('Invalid aggregation interval');
  const map = new Map<number,{sum:number; min:number; max:number; count:number}>();
  for (const s of samples) {
    const time = Math.floor(s.time/intervalMs)*intervalMs;
    let b=map.get(time);
    if(!b){b={sum:0,min:Infinity,max:-Infinity,count:0}; map.set(time,b);}
    b.sum+=s.value; b.count++; b.min=Math.min(b.min,s.value); b.max=Math.max(b.max,s.value);
  }
  return [...map.entries()].sort(([a],[b])=>a-b).map(([time,b])=>({time,count:b.count,value:method==='mean'?b.sum/b.count:b[method]}));
}
/** Rendering only: preserve endpoints and chronological min/max within each time-order bucket. */
export function downsample(samples: readonly Sample[], maxPoints=2000): Sample[] {
  if (samples.length <= maxPoints) return [...samples];
  const blocks = Math.max(1, Math.floor((maxPoints-2)/2));
  if (maxPoints<4) return [samples[0],samples[samples.length-1]].slice(0,maxPoints);
  const result: Sample[] = [samples[0]];
  for(let i=0;i<blocks;i++){
    const start=1+Math.floor(i*(samples.length-2)/blocks);
    const stop=1+Math.floor((i+1)*(samples.length-2)/blocks);
    let lo=start, hi=start;
    for(let j=start+1;j<stop;j++){if(samples[j].value<samples[lo].value)lo=j;if(samples[j].value>samples[hi].value)hi=j;}
    for(const j of [...new Set([lo,hi])].sort((a,b)=>a-b)) result.push(samples[j]);
  }
  result.push(samples[samples.length-1]);
  return result;
}
export function movingAverage(samples: readonly Sample[], window=10): [number,number][] {
  const w=Math.max(1,Math.floor(window)||10);
  let sum=0;
  return samples.map((s,i)=>{
    sum+=s.value;
    if(i>=w) sum-=samples[i-w].value;
    return [s.time,sum/Math.min(i+1,w)];
  });
}
export function csvContent(readings: readonly TelemetryReading[], descriptors: readonly SensorDescriptor[]): string {
  const units=new Map(descriptors.map(s=>[s.code,s.unit??'']));
  const cell=(value:unknown):string=>{
    // Only untrusted string cells are neutralized; actual numeric values stay numeric.
    const text=String(value??'');
    const safe=typeof value==='string'&&/^[\s]*[=+\-@]/.test(text)&&numericValue(value)===undefined ? "'"+text : text;
    return '"'+safe.replaceAll('"','""')+'"';
  };
  const rows=[['Timestamp','Sensor Code','Unit','Value','Raw Value','Event ID'],...deduplicate(readings).map(r=>[r.timestamp,r.sensor_code,units.get(r.sensor_code)??'',r.value,r.raw_value??r.value,r.event_id??''])];
  return '\uFEFF'+rows.map(row=>row.map(cell).join(',')).join('\r\n');
}
