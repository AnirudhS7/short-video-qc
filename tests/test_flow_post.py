import json, tempfile, unittest, subprocess, shutil
from pathlib import Path
from flow_post import parse_asr, ass_text, prepare, run, probe

class FlowPostTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.d=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def write(self,name,payload):
        p=self.d/name; p.write_text(json.dumps(payload)); return p
    def test_word_groups_and_offset(self):
        p=self.write('a.json',[{'start':0,'end':2,'text':'See the light now','words':[{'start':0,'end':.4,'word':'See'},{'start':.4,'end':.6,'word':' the'},{'start':.6,'end':1,'word':' light'},{'start':1,'end':2,'word':' now'}]}])
        cues=parse_asr(p,3,3)
        self.assertEqual([(c.start,c.end,c.text) for c in cues],[(3,4,'See the light'),(4,5,'now')]);self.assertIn('0:00:03.00',ass_text(cues))
    def test_segment_fallback_and_explicit_correction(self):
        p=self.write('a.json',{'segments':[{'start':.1,'end':1.5,'text':'dark light'}]}); c=parse_asr(p,0,2,{'0':'blue light'})
        self.assertEqual(c[0].text,'blue light');self.assertEqual(c[0].start,.1)
    def test_missing_second_scene_fails_before_output(self):
        with self.assertRaisesRegex(ValueError,'missing'):
            prepare([self.d/'one.mp4',self.d/'two.mp4'],[self.d/'a.json',self.d/'b.json'])
    def test_tiny_pipeline_and_qc(self):
        clips=[]; texts=[]
        for i in range(2):
            p=self.d/f'{i}.mp4'; subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=72x128:rate=24','-f','lavfi','-i','sine=frequency=500:sample_rate=48000','-t','1','-c:v','libx264','-c:a','aac','-threads','1',str(p)],check=True);clips.append(p)
            texts.append(self.write(f'{i}.json',[{'start':.1,'end':.8,'text':'test words'}]))
        out=self.d/'out.mp4'; result=run(clips,texts,out,width=108,height=192,min_duration=1.8,max_duration=2.2)
        self.assertTrue(result['pass'],result);self.assertEqual(result['resolution'],[108,192]);self.assertEqual(result['fps'],30);self.assertEqual(len(result['speech_windows']),2)
    def test_silent_source_rejects(self):
        p=self.d/'a.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=72x128:rate=24','-f','lavfi','-i','anullsrc=r=48000:cl=mono','-t','1','-c:v','libx264','-c:a','aac','-threads','1',str(p)],check=True)
        j=self.write('a.json',[{'start':.1,'end':.9,'text':'words'}])
        q=self.d/'second.mp4';shutil.copyfile(p,q)
        with self.assertRaisesRegex(ValueError,'silent'):
            prepare([p,q],[j,j])
    def test_single_scene_requires_explicit_opt_in(self):
        p=self.d/'one.mp4';p.touch(); j=self.write('a.json',[])
        with self.assertRaisesRegex(ValueError,'Exactly two'):
            prepare([p],[j])
    def test_single_scene_rejects_extra_source(self):
        p=self.d/'one.mp4';p.touch();j=self.write('a.json',[])
        with self.assertRaisesRegex(ValueError,'Exactly one'):
            prepare([p,p],[j,j],single_scene=True)
    def test_single_scene_tiny_pipeline(self):
        p=self.d/'a.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=72x128:rate=24','-f','lavfi','-i','sine=frequency=500:sample_rate=48000','-t','1','-c:v','libx264','-c:a','aac','-threads','1',str(p)],check=True)
        j=self.write('a.json',[{'start':.1,'end':.8,'text':'native audio'}]);out=self.d/'single.mp4'
        result=run([p],[j],out,width=108,height=192,min_duration=.9,max_duration=1.1,single_scene=True)
        self.assertTrue(result['pass'],result);self.assertEqual(len(result['sources']),1);self.assertEqual(len(result['speech_windows']),1);self.assertAlmostEqual(result['duration'],1,places=1)
    def test_single_scene_silent_rejected(self):
        p=self.d/'a.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=72x128:rate=24','-f','lavfi','-i','anullsrc=r=48000:cl=mono','-t','1','-c:v','libx264','-c:a','aac','-threads','1',str(p)],check=True)
        j=self.write('a.json',[{'start':.1,'end':.9,'text':'words'}]);
        with self.assertRaisesRegex(ValueError,'silent'):
            prepare([p],[j],single_scene=True)
    def test_duplicate_scene_rejected(self):
        p=self.d/'a.mp4';p.touch();j=self.write('a.json',[])
        with self.assertRaisesRegex(ValueError,'same'):
            prepare([p,p],[j,j])
    def test_correction_deletion_preserves_timing(self):
        p=self.write('a.json',[{'start':0,'end':1.5,'words':[{'start':0,'end':.5,'word':'That'},{'start':.5,'end':.7,'word':' extra'},{'start':.7,'end':1.5,'word':' light'}]}]);c=parse_asr(p,0,2,{'0:1':''});self.assertEqual(c[0].text,'That light');self.assertEqual((c[0].start,c[0].end),(0,1.5))
    def test_wrong_correction_index_fails(self):
        p=self.write('a.json',[{'start':0,'end':1,'text':'Hi'}]);
        with self.assertRaisesRegex(ValueError,'Unknown correction'):
            parse_asr(p,0,2,{'9':'test'})
if __name__=='__main__': unittest.main()
