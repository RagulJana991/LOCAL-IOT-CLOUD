import type { EChartsOption } from 'echarts';
import {aggregate,downsample,histogram,movingAverage,stats,type Sample,type SensorDescriptor} from './analytics';
export type ChartMode = 'line'|'points'|'area'|'histogram'|'bar'|'gauge'|'box';
export type ChartPreferences = { mode:ChartMode; dark:boolean; bins:number; intervalMs:number; aggregation:'mean'|'min'|'max'; average:boolean; markers:boolean; lineWidth:number; thresholds:boolean; zoom?:{start:number;end:number}; timeDomain?:{min:number;max:number} };
export type SeriesInput = {sensor:SensorDescriptor; samples:Sample[]; color:string};
const fmt=(v:number)=>Number.isFinite(v)?new Intl.NumberFormat(undefined,{maximumFractionDigits:3}).format(v):'—';
export const formatValue=fmt;
const gradient=(color:string)=>({type:'linear' as const,x:0,y:0,x2:0,y2:1,colorStops:[{offset:0,color:color+'55'},{offset:1,color:color+'08'}]});
export function buildChartOption(inputs:SeriesInput[],p:ChartPreferences):EChartsOption {
  const fg=p.dark?'#a7b6cc':'#526174', text=p.dark?'#e8f1ff':'#142539', grid=p.dark?'#28384c':'#dce5ed', background=p.dark?'#142135':'#ffffff';
  const first=inputs[0]; const unit=first?.sensor.unit??'';
  const common:EChartsOption={animation:false,backgroundColor:'transparent',textStyle:{color:fg,fontFamily:'Inter, system-ui, sans-serif'},tooltip:{trigger:'axis',confine:true,backgroundColor:background,borderColor:grid,textStyle:{color:text},axisPointer:{type:'cross'},valueFormatter:(v)=>typeof v==='number'?fmt(v)+(unit?' '+unit:''):String(v??'')},legend:{show:inputs.length>1||p.average,textStyle:{color:fg},top:1},grid:{left:10,right:14,top:inputs.length>1||p.average?37:15,bottom:43,containLabel:true},aria:{enabled:true}};
  const axis={axisLine:{show:false},axisTick:{show:false},axisLabel:{color:fg,fontSize:10},splitLine:{lineStyle:{color:grid,type:'dashed' as const}}};
  if(!first)return common;
  if(p.mode==='gauge'){
    const s=stats(first.samples);
    if(!s)return common;
    const configured=Number.isFinite(first.sensor.min)&&Number.isFinite(first.sensor.max)&&first.sensor.min!<first.sensor.max!;
    let min=configured?first.sensor.min!:unit==='%'?0:s.min,max=configured?first.sensor.max!:unit==='%'?100:s.max;
    if(!configured && min===max){const pad=Math.max(Math.abs(min)*.05,1); min-=pad;max+=pad;}
    // Display out-of-range values honestly; widen scale rather than pinning a misleading needle.
    min=Math.min(min,s.latest.value); max=Math.max(max,s.latest.value);
    return {...common,legend:{show:false},tooltip:{trigger:'item',valueFormatter:v=>String(v)},series:[{type:'gauge',min,max,startAngle:210,endAngle:-30,radius:'90%',center:['50%','56%'],splitNumber:5,progress:{show:true,width:16,roundCap:true,itemStyle:{color:first.color}},axisLine:{roundCap:true,lineStyle:{width:16,color:[[1,grid]]}},axisTick:{show:false},splitLine:{length:8,lineStyle:{color:fg}},axisLabel:{color:fg,formatter:v=>fmt(v)},pointer:{show:true,length:'57%',width:4,itemStyle:{color:first.color}},title:{fontSize:11,color:fg,offsetCenter:[0,'72%']},detail:{fontSize:26,color:text,offsetCenter:[0,'45%'],formatter:v=>fmt(v)+(unit?' '+unit:'')},data:[{name:configured?'Configured range (expanded for actual value if needed)':unit==='%'?'Percent · 0–100 reference':'Observed range',value:s.latest.value}]}]};
  }
  if(p.mode==='histogram'){
    const bins=histogram(first.samples,p.bins);
    return {...common,legend:{show:false},tooltip:{trigger:'axis',axisPointer:{type:'shadow'},valueFormatter:v=>String(v)+' readings'},xAxis:{type:'category',data:bins.map((b,i)=>b.low===b.high?fmt(b.low):fmt(b.low)+'–'+fmt(b.high)+(i===bins.length-1?' (incl.)':'')),...axis,axisLabel:{color:fg,fontSize:10,rotate:bins.length>8?35:0},name:unit,nameLocation:'end',splitLine:{show:false}},yAxis:{type:'value',name:'Readings',minInterval:1,...axis},grid:{left:8,right:12,top:25,bottom:45,containLabel:true},series:[{type:'bar',name:'Frequency',data:bins.map(b=>b.count),barCategoryGap:'2%',itemStyle:{color:first.color,borderRadius:[4,4,0,0]}}]};
  }
  if(p.mode==='box'){
    const data=inputs.flatMap(i=>{const s=stats(i.samples);return s?[[s.min,s.q1,s.median,s.q3,s.max]]:[]});
    return {...common,legend:{show:false},tooltip:{trigger:'item'},xAxis:{type:'category',data:inputs.filter(i=>i.samples.length).map(i=>i.sensor.name),...axis,splitLine:{show:false}},yAxis:{type:'value',name:unit,...axis,scale:true},series:[{type:'boxplot',name:'Min / Q1 / median / Q3 / max',data,itemStyle:{color:first.color+'44',borderColor:first.color,borderWidth:2}}]};
  }
  const timeAxis:EChartsOption['xAxis']={type:'time',min:p.timeDomain?.min,max:p.timeDomain?.max,...axis,splitLine:{show:false},axisLabel:{color:fg,fontSize:10,hideOverlap:true}};
  const zoom=[{type:'inside' as const,start:p.zoom?.start??0,end:p.zoom?.end??100,filterMode:'none' as const},{type:'slider' as const,start:p.zoom?.start??0,end:p.zoom?.end??100,height:18,bottom:5,borderColor:grid,backgroundColor:background,fillerColor:first.color+'22',textStyle:{color:fg},handleStyle:{color:first.color},showDetail:false,filterMode:'none' as const}];
  const series:NonNullable<EChartsOption['series']> = [];
  for(const item of inputs){
    const {sensor,samples,color}=item;
    const chartSamples=downsample(samples);
    const data=chartSamples.map(s=>[s.time,s.value]);
    const thresholds=p.thresholds?[{name:'Lower threshold',yAxis:sensor.lowerThreshold},{name:'Upper threshold',yAxis:sensor.upperThreshold}].filter(t=>Number.isFinite(t.yAxis)): [];
    const markLine=thresholds.length?{symbol:'none' as const,lineStyle:{color:'#F59E0B',type:'dashed' as const},label:{color:'#F59E0B'},data:thresholds as {name:string;yAxis:number}[]}:undefined;
    if(p.mode==='bar'){
      const buckets=aggregate(samples,p.intervalMs,p.aggregation);
      series.push({type:'bar',name:sensor.name,data:buckets.map(b=>[b.time,b.value]),itemStyle:{color,borderRadius:[3,3,0,0]},markLine});
    }else if(p.mode==='points'){
      series.push({type:'scatter',name:sensor.name,data,symbolSize:5,itemStyle:{color,opacity:.75},markLine});
    }else{
      series.push({type:'line',name:sensor.name,data,showSymbol:p.markers||data.length===1,symbolSize:5,smooth:false,connectNulls:false,lineStyle:{width:p.lineWidth,color},itemStyle:{color},areaStyle:p.mode==='area'?{color:gradient(color)}:undefined,markLine});
      if(p.average){
        const sm=movingAverage(samples); const averagePoints=downsample(sm.map(([time,value],i)=>({time,value,reading:samples[i].reading})));
        series.push({type:'line',name:sensor.name+' · MA(10)',data:averagePoints.map(s=>[s.time,s.value]),showSymbol:false,lineStyle:{width:1.5,color,type:'dashed'},itemStyle:{color}});
      }
    }
  }
  return {...common,xAxis:timeAxis,yAxis:{type:'value',name:unit,scale:true,...axis},dataZoom:zoom,series};
}
