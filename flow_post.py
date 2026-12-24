#!/usr/bin/env python3
"""Edit one or two native-audio generative video scenes; no generated speech/captions."""
from __future__ import annotations
import argparse, json, math, re, subprocess, tempfile
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

TARGET_LUFS=-16
@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str

def cmd(args, cwd=None):
    p=subprocess.run([str(v) for v in args],cwd=cwd,capture_output=True,text=True)
    if p.returncode: raise ValueError(f'{args[0]} failed: {p.stderr[-1500:]}')
    return p.stdout,p.stderr

def probe(path):
    stdout,_=cmd(['ffprobe','-v','error','-show_streams','-show_format','-of','json',path]); return json.loads(stdout)

def db_stats(path,start=None,end=None):
    args=['ffmpeg','-hide_banner','-nostats','-threads','1']
    if start is not None:args+=['-ss',f'{start:.6f}']
    args+=['-i',path]
    if end is not None:args+=['-t',f'{end-start:.6f}']
    args+=['-map','0:a:0','-vn','-af','volumedetect','-f','null','-']
    _,err=cmd(args)
    def get(k):
        match=re.search(k+r':\s*(-?inf|[-\d.]+) dB',err)
        if not match:raise ValueError(f'No {k} measurement')
        v=float(match[1]);return v if math.isfinite(v) else -100.0
    return {'mean_dbfs':get('mean_volume'),'peak_dbfs':get('max_volume')}

def valid_time(s,e,limit):
    if not (math.isfinite(s) and math.isfinite(e) and 0<=s<e and s<limit and e<=limit+.15):raise ValueError(f'Invalid ASR interval {s}–{e} for {limit:.2f}s clip')
    return s,min(e,limit)

def parse_asr(path,offset,duration,corrections=None):
    """Actual ASR segments or words; explicit index corrections only; omitted words may use ''."""
    corrections=corrections or {}; data=json.loads(Path(path).read_text()); segments=data.get('segments') if isinstance(data,dict) else data
    if not isinstance(segments,list) or not segments:raise ValueError(f'Missing ASR segments: {path}')
    cues=[]; used=set()
    for i,seg in enumerate(segments):
        s,e=valid_time(float(seg['start']),float(seg['end']),duration)
        words=seg.get('words')
        if str(i) in corrections or not words:
            key=str(i); used.add(key) if key in corrections else None
            phrase=str(corrections.get(key,seg.get('text',''))).strip()
            if not phrase:continue
            if len(phrase.split())>6 or len(phrase)>44:raise ValueError(f'Segment {i} is too long for sparse captions; provide actual word timestamps or a reviewed concise correction')
            cues.append(Cue(s+offset,e+offset,phrase));continue
        group=[]
        def flush():
            if group:
                cues.append(Cue(group[0][0]+offset,group[-1][1]+offset,' '.join(w[2] for w in group)));group.clear()
        for j,w in enumerate(words):
            a,b=valid_time(float(w['start']),float(w['end']),duration)
            if a<s-.15 or b>e+.15:raise ValueError('Word lies outside segment')
            key=f'{i}:{j}';used.add(key) if key in corrections else None
            phrase=str(corrections.get(key,w.get('word',''))).strip()
            if not phrase:continue
            if group and (len(group)>=3 or a-group[-1][1]>.60 or len(' '.join(x[2] for x in group)+' '+phrase)>32):flush()
            group.append((a,b,phrase))
            if re.search(r'[?!.,;:]$',phrase):flush()
        flush()
    if set(corrections)-used:raise ValueError('Unknown correction keys: '+', '.join(sorted(set(corrections)-used)))
    if not cues:raise ValueError('No actual speech captions')
    for a,b in zip(cues,cues[1:]):
        if a.end>b.start+.025:raise ValueError('Overlapping or unsorted ASR cues')
    return cues

def timecode(t):
    n=round(t*100); h,n=divmod(n,360000);m,n=divmod(n,6000);s,cs=divmod(n,100)
    return f'{h}:{m:02d}:{s:02d}.{cs:02d}'

def ass_text(cues):
    head='''[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Dialogue,DejaVu Sans,68,&H00FFFFFF,&H00FFFFFF,&H00111012,&H70000000,-1,0,0,0,100,100,0,0,1,5,2,2,105,105,360,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    def clean(x):return x.replace('\\','／').replace('{','（').replace('}','）').replace('\n',' ')
    return head+''.join(f'Dialogue: 0,{timecode(c.start)},{timecode(c.end)},Dialogue,,0,0,0,,{clean(c.text)}\n' for c in cues)

def prepare(clips,asrs,corrections=None,*,single_scene=False):
    expected=1 if single_scene else 2
    if len(clips)!=expected or len(asrs)!=expected:raise ValueError('Exactly one video and one ASR input required in single-scene mode' if single_scene else 'Exactly two video and two ASR inputs required')
    clips=[Path(p).resolve() for p in clips];asrs=[Path(p).resolve() for p in asrs]
    for p in clips+asrs:
        if not p.is_file():raise ValueError(f'missing input: {p}')
    if expected==2 and clips[0]==clips[1]:raise ValueError('same scene supplied twice')
    if corrections is None:corrections=[{} for _ in clips]
    if not isinstance(corrections,list) or len(corrections)!=expected or any(not isinstance(c,dict) for c in corrections):raise ValueError('Corrections must be one dictionary for each scene')
    metadata=[]; cues=[]; offset=0
    for i,(clip,asr) in enumerate(zip(clips,asrs)):
        p=probe(clip); videos=[s for s in p['streams'] if s['codec_type']=='video']; audios=[s for s in p['streams'] if s['codec_type']=='audio']
        if not videos or not audios:raise ValueError(f'Source {i+1} missing native video or audio')
        v,a=videos[0],audios[0];dur=float(v.get('duration',p['format']['duration']));adur=float(a.get('duration',p['format']['duration']))
        if abs(dur-adur)>.25:raise ValueError('Source audio/video duration mismatch')
        if abs(v['width']/v['height']-9/16)>.01 or v.get('sample_aspect_ratio','1:1') not in ('1:1','N/A','0:1'):raise ValueError('Source must be square-pixel vertical 9:16; no hidden cropping')
        stats=db_stats(clip)
        if stats['mean_dbfs']<-45 or stats['peak_dbfs']<-30:raise ValueError(f'Source {i+1} silent or nearly silent')
        cs=parse_asr(asr,offset,dur,corrections[i]);cues.extend(cs)
        metadata.append({'source':str(clip),'resolution':[v['width'],v['height']],'fps':float(Fraction(v['avg_frame_rate'])),'duration':dur,'audio_duration':adur,'audio_stats':stats,'cue_count':len(cs)})
        offset+=dur
    return clips,metadata,cues,offset

def loudnorm_measure(path):
    _,stderr=cmd(['ffmpeg','-hide_banner','-nostats','-threads','1','-i',path,'-map','0:a:0','-af','loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-f','null','-'])
    match=re.search(r'\{\s*"input_i".*?\}',stderr,re.S)
    if not match:raise ValueError('Loudness measurement missing')
    data=json.loads(match[0]);
    if not math.isfinite(float(data['input_i'])):raise ValueError('Cannot normalize silent audio')
    return data

def run(clips,asrs,out,*,width=1080,height=1920,min_duration=None,max_duration=None,corrections=None,single_scene=False):
    if width*16 != height*9 or width%2 or height%2:raise ValueError('Output dimensions must be even vertical 9:16')
    clips,meta,cues,duration=prepare(clips,asrs,corrections,single_scene=single_scene)
    min_duration=(8 if single_scene else 14) if min_duration is None else min_duration;max_duration=(10 if single_scene else 18) if max_duration is None else max_duration
    if not min_duration<=duration<=max_duration:raise ValueError(f'Runtime {duration:.3f}s outside permitted {min_duration}–{max_duration}s')
    out=Path(out).resolve();out.parent.mkdir(parents=True,exist_ok=True)
    if out.exists():raise ValueError('Output exists; refusing overwrite')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        base=Path(tmp);ass=base/'captions.ass';ass.write_text(ass_text(cues)); wav=base/'native.wav'; final=base/'final.mp4'
        inputs=[arg for p in clips for arg in ('-i',p)]
        agraph=';'.join(f'[{i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=duration={m["duration"]:.6f},asetpts=PTS-STARTPTS[a{i}]' for i,m in enumerate(meta))+(';[a0]anull[a]' if single_scene else ';[a0][a1]concat=n=2:v=0:a=1[a]')
        cmd(['ffmpeg','-v','error','-threads','1',*inputs,'-filter_complex_threads','1','-filter_complex',agraph,'-map','[a]','-c:a','pcm_s16le',wav]); loud=loudnorm_measure(wav)
        norm='loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:measured_I={input_i}:measured_TP={input_tp}:measured_LRA={input_lra}:measured_thresh={input_thresh}:offset={target_offset}'.format(**loud)
        vgraph=';'.join(f'[{i}:v]scale={width}:{height}:flags=lanczos,setsar=1,fps=30,trim=duration={m["duration"]:.6f},setpts=PTS-STARTPTS[v{i}]' for i,m in enumerate(meta))+(';[v0]subtitles=captions.ass[v]' if single_scene else ';[v0][v1]concat=n=2:v=1:a=0,subtitles=captions.ass[v]')
        cmd(['ffmpeg','-v','error','-threads','1',*inputs,'-i',wav,'-filter_complex_threads','1','-filter_complex',vgraph,'-map','[v]','-map',f'{len(clips)}:a:0','-af',norm,'-ar','48000','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-r','30','-threads','2','-c:a','aac','-b:a','192k','-movflags','+faststart','-shortest',final],cwd=base)
        report=qc(final,width,height,duration,cues,meta)
        report['source_loudness_lufs']=float(loud['input_i']);report['scene_mode']='single' if single_scene else 'two'; report['upscale_disclosure']='Lanczos source upscale and 24→30 fps frame-rate conversion when applicable; no native 1080p or interpolated motion claim.'
        if not report['pass']:raise ValueError('QC failed: '+json.dumps(report))
        final.replace(out);out.with_suffix('.ass').write_text(ass.read_text()); out.with_suffix('.qc.json').write_text(json.dumps(report,indent=2))
    return report

def qc(path,width,height,duration,cues,meta):
    p=probe(path);v=next(s for s in p['streams'] if s['codec_type']=='video'); a=next(s for s in p['streams'] if s['codec_type']=='audio');d=float(p['format']['duration']);fps=float(Fraction(v['avg_frame_rate']))
    cmd(['ffmpeg','-v','error','-xerror','-threads','1','-i',path,'-map','0:v:0','-map','0:a:0','-f','null','-'])
    loud=loudnorm_measure(path); full=db_stats(path)
    speech=[]
    for c in cues:
        if c.end-c.start<.08:continue
        s=db_stats(path,c.start,c.end);speech.append({'start':c.start,'end':c.end,'text':c.text,**s,'audible':s['mean_dbfs']>=-40 and s['peak_dbfs']>=-25})
    # Loudness technical checks don't independently establish intelligibility: ASR and listening review remain needed.
    checks={'resolution':[v['width'],v['height']]==[width,height],'fps':fps==30,'duration':abs(d-duration)<.18,'aac':a['codec_name']=='aac','h264':v['codec_name']=='h264','audio_lufs':abs(float(loud['input_i'])-TARGET_LUFS)<=2,'true_peak':float(loud['input_tp'])<=0.0,'full_decode':True,'audible_speech_windows':bool(speech) and all(s['audible'] for s in speech)}
    return {'pass':all(checks.values()),'checks':checks,'resolution':[v['width'],v['height']],'fps':fps,'duration':d,'loudness_lufs':float(loud['input_i']),'true_peak_dbtp':float(loud['input_tp']),'audio_stats':full,'speech_windows':speech,'sources':meta,'limitation':'Signal measurements plus source ASR are not independent verification of speech intelligibility, transcription accuracy, or visual taste. Review decoded final audio/video before publishing.'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--scene1',required=True);p.add_argument('--scene2');p.add_argument('--single-scene',action='store_true',help='Explicitly use exactly one self-contained 8–10 second scene');p.add_argument('--asr1',required=True);p.add_argument('--asr2');p.add_argument('--output',required=True);p.add_argument('--corrections',help='JSON array of one correction dictionary per scene, indexed segment or segment:word');p.add_argument('--preflight',action='store_true');args=p.parse_args()
    try:
        if args.single_scene and (args.scene2 is not None or args.asr2 is not None):raise ValueError('Single-scene mode rejects any scene2 or asr2 input')
        if not args.single_scene and (not args.scene2 or not args.asr2):raise ValueError('Two-scene default requires --scene2 and --asr2; use explicit --single-scene for one self-contained clip')
        clips=[args.scene1] if args.single_scene else [args.scene1,args.scene2];asrs=[args.asr1] if args.single_scene else [args.asr1,args.asr2]
        c=json.loads(Path(args.corrections).read_text()) if args.corrections else None
        if args.preflight:
            _,meta,cues,duration=prepare(clips,asrs,c,single_scene=args.single_scene);lo,hi=(8,10) if args.single_scene else (14,18)
            if not lo<=duration<=hi:raise ValueError(f'Runtime {duration:.3f}s outside permitted {lo}–{hi}s')
            print(json.dumps({'sources':meta,'scene_mode':'single' if args.single_scene else 'two','duration':duration,'cues':[x.__dict__ for x in cues]},indent=2))
        else: print(json.dumps(run(clips,asrs,args.output,corrections=c,single_scene=args.single_scene),indent=2))
    except (ValueError,OSError,KeyError,TypeError) as e:p.exit(2,f'Error: {e}\n')

if __name__=='__main__':main()
