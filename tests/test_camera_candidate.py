# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic emission/identity checks; never proof of camera movement in-game."""
import copy
import hashlib
from pathlib import Path
import struct
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "tools"))
from camera_codegen import cache_options, header, singleton_address, transform, validate_contract
import recomp


def fixture():
    base=0x10000000
    image=bytearray(512)
    struct.pack_into("<III",image,64, (15<<26)|(4<<16)|0x1000,
                     (31<<21)|8, (35<<26)|(4<<21)|(2<<16)|0x70)
    image=bytes(image); elf=b"synthetic executable"
    sites=[dict(pc=base,word=0,role="begin")]
    sites += [dict(pc=base+i*4,word=0,role="query",mask=mask)
              for i,mask in enumerate([0x10,0x40,0x80,0x20]*2,1)]
    sites += [dict(pc=base+i*4,word=0,role="scale",horizontal=i>10) for i in range(9,13)]
    contract=dict(format="undead-knights-normal-camera-v1",elf_sha256=hashlib.sha256(elf).hexdigest(),
                  image_sha256=hashlib.sha256(image).hexdigest(),image_base=base,entry=base,end=base+52,
                  span_sha256=hashlib.sha256(image[:52]).hexdigest(),sites=sites,
                  buttons_offset=4,blocked_offset=12,pad_span=16,singleton_getter=base+64,pad_global=base+0x70)
    text=f"void f_{base:08x}(CpuState *s) {{\n"+"\n".join(
        f"    sr_begin(s, 0x{s['pc']:08x}u, 0x{s['word']:08x}u); /* synthetic operation */" for s in sites)+"\n}\n"
    return contract,elf,image,text


def guidance_fixture():
    c,elf,old,normal=fixture();base=c["image_base"]
    image=bytearray(old+bytes(512))
    def put(offset,word):struct.pack_into("<I",image,offset,word)
    def imm(op,source,target,value):return op<<26|source<<21|target<<16|value
    callback,target=base+0x100,base+0x180
    put(0x108,imm(35,16,4,16));put(0x10c,imm(9,4,5,32))
    put(0x110,imm(35,2,4,16));put(0x114,imm(9,4,5,24))
    put(0x128,3<<26|(target>>2)&0x3ffffff)
    put(0x200,31<<21|8);put(0x204,imm(35,4,2,24))
    put(0x208,31<<21|8);put(0x20c,imm(32,4,2,64))
    put(0x220,imm(15,0,5,0x1000));put(0x224,imm(9,5,5,0x300));put(0x228,imm(43,17,5,16))
    put(0x248,3<<26|((base+0x270)>>2)&0x3ffffff);put(0x24c,imm(13,0,5,0x200))
    put(0x280,31<<21|8);put(0x284,imm(49,4,0,100))
    put(0x31c,base+0x240)
    sites=[]
    for offset,dest in ((0x194,12),(0x1b4,22)):
        word=17<<26|16<<21|dest<<6|6
        put(offset,word);put(offset-12,3<<26|((base+0x280)>>2)&0x3ffffff)
        sites.append(dict(pc=base+offset,word=word,axis="x",getter=base+0x280))
    def span(start,end):return dict(entry=base+start,end=base+end,span_sha256=hashlib.sha256(image[start:end]).hexdigest())
    c["format"]="undead-knights-camera-guidance-v2"
    c["guidance"]=dict(callback=span(0x100,0x140),target=span(0x180,0x1c0),target_call=base+0x128,
        provider_lookup=base+0x108,right_lookup=base+0x110,provider_getter=base+0x200,
        state_getter=base+0x208,human_constructor=base+0x220,right_held=span(0x240,0x260),
        held_getter=base+0x270,axis_sites=sites)
    c["guidance"]["right_held"]["held_call"]=base+0x248
    c["image_sha256"]=hashlib.sha256(image).hexdigest()
    callback_text=f"void f_{callback:08x}(CpuState *s) {{ (void)s; }}\n"
    target_text=f"void f_{target:08x}(CpuState *s) {{\n"+"\n".join(
        f"sr_begin(s, 0x{x['pc']:08x}u, 0x{x['word']:08x}u);" for x in sites)+"\n}\n"
    return c,elf,bytes(image),[normal,callback_text,target_text]


class CameraCandidateTests(unittest.TestCase):
    def test_guidance_derived_fields_wrapper_and_only_owned_axis_sites(self):
        c,elf,image,texts=guidance_fixture()
        validate_contract(c,elf,image,c["image_base"])
        self.assertEqual(c["guidance"]["derived"]["provider_offset"],24)
        self.assertEqual(c["guidance"]["derived"]["human_vtable"],c["image_base"]+0x300)
        emitted={c["entry"],c["guidance"]["callback"]["entry"],c["guidance"]["target"]["entry"]}
        output=transform(texts,c,emitted,{})
        wrapper=output[1]
        self.assertEqual(wrapper.count("uk_camera_title_guidance_enter(s)"),1)
        self.assertEqual(wrapper.count("uk_camera_title_guidance_leave(s, _uk_token)"),1)
        self.assertLess(wrapper.index("SR_TAIL_DRAIN(s)"),wrapper.index("uk_camera_title_guidance_leave"))
        self.assertEqual(output[2].count("uk_camera_title_guidance_axis(s, true"),2)
        self.assertNotIn("guidance_axis",output[0])
        self.assertIn("UK_GUIDANCE_PROVIDER_GETTER",header(c))

    def test_guidance_wrong_r_method_consumer_or_provider_is_refused(self):
        c,elf,image,_=guidance_fixture()
        for offset,word in ((0x24c,13<<26|5<<16|0x100), (0x204,32<<26|4<<21|2<<16|24),
                            (0x128,0), (0x188,0), (0x31c,0)):
            bad=copy.deepcopy(c);data=bytearray(image);struct.pack_into("<I",data,offset,word)
            bad["image_sha256"]=hashlib.sha256(data).hexdigest()
            for section in ("callback","target","right_held"):
                span=bad["guidance"][section]
                span["span_sha256"]=hashlib.sha256(data[span["entry"]-bad["image_base"]:span["end"]-bad["image_base"]]).hexdigest()
            with self.subTest(offset=offset),self.assertRaises(ValueError):validate_contract(bad,elf,bytes(data),bad["image_base"])

    def test_guidance_rejects_nonordinary_or_missing_owners(self):
        c,_,_,texts=guidance_fixture();g=c["guidance"]
        emitted={c["entry"],g["callback"]["entry"],g["target"]["entry"]}
        for body in (texts[:2],texts+[texts[1]],[texts[0],texts[1]+"_gpr1",texts[2]]):
            with self.assertRaises(ValueError):transform(body,c,emitted,{})
        with self.assertRaises(ValueError):transform(texts,c,emitted,{g["callback"]["entry"]:1})

    def test_native_emitted_wrapper_cleans_scope_on_early_return_tail_and_capture(self):
        c,_,_,texts=guidance_fixture();callback=c["guidance"]["callback"]["entry"]
        emitted={c["entry"],callback,c["guidance"]["target"]["entry"]}
        texts[1]=f"""void f_{callback:08x}(CpuState *s) {{
            if (!scope.active) abort();
            s->r[29]=17;
            if (s->r[0]==2 || s->r[0]==3) s->flow_kind=s->r[0];
            if (s->r[0]==4) uk_guidance_invalidate(&scope);
            return;
        }}"""
        wrapped=transform(texts,c,emitted,{})[1]
        environment=recomp.environment();compiler=shutil.which("gcc",path=environment["PATH"])
        if not compiler:raise RuntimeError("Pinned GCC required")
        with tempfile.TemporaryDirectory(dir=ROOT/"build/tmp",prefix="guidance-wrapper-") as temp:
            temp=Path(temp)
            (temp/"camera_adapter.h").write_text('''#include <stdlib.h>
#include "camera_guidance.h"
typedef struct { unsigned r[32]; unsigned flow_kind; } CpuState;
typedef UkGuidanceToken UkTitleGuidanceToken;
extern UkGuidanceScope scope;
UkTitleGuidanceToken uk_camera_title_guidance_enter(CpuState *s);
void uk_camera_title_guidance_leave(CpuState *s,UkTitleGuidanceToken token);
void fixture_tail(CpuState *s);
#define SR_TAIL_DRAIN(s) fixture_tail(s)
''')
            source='''#include "camera_adapter.h"
UkGuidanceScope scope;
UkTitleGuidanceToken uk_camera_title_guidance_enter(CpuState *s) {
    (void)s; return uk_guidance_enter(&scope,123,true);
}
void uk_camera_title_guidance_leave(CpuState *s,UkTitleGuidanceToken token) {
    (void)s; uk_guidance_leave(&scope,token);
}
void fixture_tail(CpuState *s) { if(s->flow_kind==2)s->flow_kind=0; }
'''+wrapped+f'''
int main(void) {{
    for(unsigned i=0;i<5;i++) {{
        CpuState s={{0}};s.r[0]=i;s.r[29]=99;
        f_{callback:08x}(&s);
        if(scope.active || s.r[29]!=(i==3?17u:99u))return 1;
    }}
    return 0;
}}
'''
            # Header is included by generated output too; protect the synthetic ABI fixture.
            h=temp/"camera_adapter.h";h.write_text('#ifndef FIXTURE_ADAPTER_H\n#define FIXTURE_ADAPTER_H\n'+h.read_text()+'\n#endif\n')
            (temp/"wrapper.c").write_text(source)
            command=[compiler,"-std=c11","-O2","-flto","-ffunction-sections","-Wl,--gc-sections",
                     "-I",str(temp),"-I",str(ROOT/"runtime"),"-I",str(recomp.FRAMEWORK/"src/core"),
                     str(temp/"wrapper.c"),str(ROOT/"runtime/camera_guidance.c"),"-o",str(temp/"wrapper.exe")]
            result=subprocess.run(command,env=environment,capture_output=True,text=True,timeout=60)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(temp/"wrapper.exe")],env=environment,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_exact_identity_and_generated_scalar_hook_counts(self):
        c,elf,image,text=fixture()
        self.assertEqual(validate_contract(c,elf,image,c["image_base"]),c)
        output=transform([text],c,{c["entry"]},{})[0]
        self.assertEqual(output.count("uk_camera_title_begin(s)"),1)
        self.assertEqual(output.count("uk_camera_title_query(s,"),8)
        self.assertEqual(output.count("uk_camera_title_weight(s,"),4)
        self.assertEqual(output.count("sr_begin(s,"),13)
        self.assertTrue(output.startswith('#include "camera_adapter.h"'))

    def test_wrong_executable_span_instruction_or_field_is_refused(self):
        c,elf,image,_=fixture()
        changes=[("elf_sha256","wrong"),("image_sha256","wrong"),("span_sha256","wrong"),
                 ("entry",True),("end",c["end"]+4),("pad_global",c["pad_global"]+4),
                 ("buttons_offset",1),("blocked_offset",4),("pad_span",4097)]
        for key,value in changes:
            bad=copy.deepcopy(c);bad[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                validate_contract(bad,elf,image,c["image_base"])
        for changes in ({"word":1},{"pc":c["entry"]},{"mask":3},{"mask":True},{"role":"arbitrary-C"}):
            bad=copy.deepcopy(c);bad["sites"][1].update(changes)
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                validate_contract(bad,elf,image,c["image_base"])

    def test_absent_ambiguous_resume_or_promoted_owner_refused(self):
        c,_,_,text=fixture()
        for texts,emitted,resume in (([],{c["entry"]},{}),([text,text],{c["entry"]},{}),
                                     ([text],set(),{}),([text],{c["entry"]},{c["entry"]:1}),
                                     ([text+"_gpr1"],{c["entry"]},{}),
                                     ([text.replace("sr_begin(s,","missing(",1)],{c["entry"]},{})):
            with self.assertRaises(ValueError):transform(texts,c,emitted,resume)

    def test_singleton_address_decodes_original_load_and_rejects_other_shapes(self):
        c,_,image,_=fixture()
        self.assertEqual(singleton_address(image,c["image_base"],c["singleton_getter"]),c["pad_global"])
        for index in (64,68,72):
            bad=bytearray(image);bad[index:index+4]=bytes(4)
            with self.assertRaises(ValueError):singleton_address(bytes(bad),c["image_base"],c["singleton_getter"])

    def test_contract_digest_enters_native_source_identity(self):
        c,_,_,_=fixture()
        before=header(c);c["sites"][1]["mask"]=0x40
        self.assertNotEqual(header(c),before)
        self.assertIn("UK_CAMERA_CONTRACT_SHA256",before)

    def test_generator_and_contract_enter_aot_key_and_absent_mode_is_unchanged(self):
        self.assertEqual(cache_options({}),{})
        parent=ROOT/"build/tmp";parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            path=Path(temp)/"synthetic.json";path.write_text("synthetic contract")
            before=cache_options({"UK_CAMERA_CONTRACT":str(path)})
            self.assertEqual(before["uk_camera_generator_sha256"],hashlib.sha256((ROOT/"tools/camera_codegen.py").read_bytes()).hexdigest())
            path.write_text("changed contract")
            self.assertNotEqual(cache_options({"UK_CAMERA_CONTRACT":str(path)}),before)


if __name__=="__main__":unittest.main()
