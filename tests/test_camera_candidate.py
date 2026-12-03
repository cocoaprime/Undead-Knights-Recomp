# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic emission/identity checks; never proof of camera movement in-game."""
import copy
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "tools"))
from camera_codegen import cache_options, header, singleton_address, transform, validate_contract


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


class CameraCandidateTests(unittest.TestCase):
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
