import contextlib
import io
import json
import unittest
from unittest.mock import patch
from pathlib import Path
from imsc_text_check import Checker, inspect_bytes, IMSC
from imsc_text_check.__main__ import main

EBU = 'ebu-tt-d-1.0.1'
TEXT = 'http://www.w3.org/ns/ttml/profile/imsc1.3/text'
NS = 'xmlns="http://www.w3.org/ns/ttml" xmlns:ttp="http://www.w3.org/ns/ttml#parameter" xmlns:tts="http://www.w3.org/ns/ttml#styling" xmlns:ittp="http://www.w3.org/ns/ttml/profile/imsc1#parameter" xmlns:ebutts="urn:ebu:tt:style" xmlns:ebuttm="urn:ebu:tt:metadata"'

def doc(body='', attrs='', region=None, target=IMSC, metadata=None):
    if region is None: region = '<region xml:id="r" tts:extent="10% 10%"/>' if target == IMSC else '<region xml:id="r" tts:origin="0% 0%" tts:extent="10% 10%"/>'
    if target == IMSC:
        base = 'ttp:contentProfiles="%s"' % TEXT
        meta = ''
    else:
        base = 'xml:lang="en" ttp:timeBase="media"'
        meta = '<ebuttm:conformsToStandard>urn:ebu:tt:distribution:2018-04</ebuttm:conformsToStandard>'
    if metadata is not None: meta = metadata
    return ('<tt %s %s %s><head><metadata>%s</metadata><layout>%s</layout></head><body><div>%s</div></body></tt>' % (NS, base, attrs, meta, region, body)).encode()

def result(data, target=IMSC): return inspect_bytes(data, 'test', target)
def has(r, check, severity='error'): return any(f['check_id'] == check and f['severity'] == severity for f in r['findings'])
def cli(args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try: code = main(args)
        except SystemExit as exc: code = exc.code
    return code, out.getvalue(), err.getvalue()

class Tests(unittest.TestCase):
    def test_cli_missing_all_args_exits_2(self): self.assertEqual(cli([])[0], 2)
    def test_cli_missing_target_exits_2(self): self.assertEqual(cli(['samples/valid-imsc13.ttml'])[0], 2)
    def test_cli_unknown_target_exits_2(self): self.assertEqual(cli(['--target','imsc1.2-text','samples/valid-imsc13.ttml'])[0], 2)
    def test_cli_missing_file_arg_exits_2(self): self.assertEqual(cli(['--target',IMSC])[0], 2)
    def test_cli_unreadable_missing_file_exits_2(self):
        code, _, err = cli(['--target',IMSC,'missing.ttml']); self.assertEqual(code,2); self.assertIn('fatal',err)
    def test_cli_exit_code_precedence_fatal_over_error_and_ok(self):
        code, out, err = cli(['--target',IMSC,'samples/valid-imsc13.ttml','samples/fail.ttml','samples/bad-xml.ttml']); self.assertEqual(code,2); self.assertIn('p_bad',out); self.assertIn('fatal',err)
        deep = doc('<div>' * 1200 + '<p begin="1s" end="2s">deep</p>' + '</div>' * 1200)
        self.assertEqual(result(deep)['status'], 'ok')
        unchecked = doc()
        original_open = open
        def open_input(name, mode):
            if name == 'deep.ttml': return io.BytesIO(deep)
            if name == 'unchecked.ttml': return io.BytesIO(unchecked)
            return original_open(name, mode)
        original_run = Checker.run
        def run_checker(checker):
            if checker.filename == 'unchecked.ttml': raise ValueError('cannot check input')
            return original_run(checker)
        with patch('builtins.open', side_effect=open_input), patch.object(Checker, 'run', run_checker):
            code, out, _ = cli(['--target', IMSC, '--json', 'deep.ttml', 'unchecked.ttml', 'samples/fail.ttml'])
        files = json.loads(out)['files']
        self.assertEqual(code, 2)
        self.assertEqual([f['status'] for f in files], ['ok', 'fatal', 'error'])
    def test_cli_json_output_schema(self):
        code, out, _ = cli(['--target', IMSC, '--json', 'samples/fail.ttml', 'samples/bad-xml.ttml'])
        obj = json.loads(out)
        self.assertEqual(code, 2)
        self.assertEqual(obj['target'], IMSC)
        self.assertEqual(set(obj), {'target', 'files', 'summary'})
        self.assertEqual(set(obj['summary']), {'files', 'errors', 'warnings', 'fatal'})
        self.assertEqual(obj['summary']['files'], 2)
        checked, fatal = obj['files']
        for entry in (checked, fatal):
            self.assertEqual(set(entry), {'file', 'status', 'fatal_error', 'findings'})
        self.assertEqual(checked['file'], 'samples/fail.ttml')
        self.assertEqual(checked['status'], 'error')
        self.assertIsNone(checked['fatal_error'])
        self.assertEqual(set(checked['findings'][0]), {'file', 'location', 'line', 'xml_id', 'check_id', 'severity', 'message'})
        self.assertEqual(fatal['status'], 'fatal')
        self.assertTrue(fatal['fatal_error'])
        self.assertEqual(fatal['findings'], [])
    def test_fatal_invalid_utf8_bytes(self): self.assertEqual(result(b'\xff')['status'],'fatal')
    def test_fatal_doctype_and_entity_rejected_pre_parse(self):
        for data in (b'<!DOCTYPE tt>', b'<!ENTITY x "y">'): self.assertEqual(result(data)['status'],'fatal')
        harmless = doc('<!-- <!DOCTYPE ignored> --><p begin="1s" end="2s"><![CDATA[<!DOCTYPE literal> <!ENTITY x "y">]]></p>')
        self.assertEqual(result(harmless)['status'], 'ok')
    def test_fatal_malformed_xml_and_wrong_root_html(self):
        for f in ('bad-xml.ttml','doctype.ttml','wrong-root.html'): self.assertEqual(cli(['--target',IMSC,'samples/'+f])[0],2)
    def test_profile_imsc13_valid_designator_passes(self): self.assertEqual(result(doc())['status'],'ok')
    def test_profile_imsc13_missing_designator_warns(self):
        data = doc().replace(TEXT.encode(), b'other')
        self.assertTrue(has(result(data), 'profile-signal', 'warning'))
        with patch('builtins.open', return_value=io.BytesIO(data)):
            code, out, err = cli(['--target', IMSC, 'warn.ttml'])
        self.assertEqual((code, err), (0, ''))
        self.assertIn('profile-signal warning', out)
    def test_profile_imsc13_removed_image_profile_errors(self): self.assertTrue(has(result(doc().replace(TEXT.encode(),b'http://www.w3.org/ns/ttml/profile/imsc1.2/image')),'profile-signal'))
    def test_profile_ebu_prohibited_content_profiles_errors(self): self.assertTrue(has(result(doc(attrs='ttp:contentProfiles="x"', target=EBU),EBU),'profile-signal'))
    def test_profile_ebu_prohibited_ttp_profile_attr_and_elem_error(self):
        for d in (doc(attrs='ttp:profile="x"',target=EBU),doc(metadata='<ttp:profile/>',target=EBU)): self.assertTrue(has(result(d,EBU),'profile-signal'))
    def test_profile_ebu_missing_xml_lang_errors(self): self.assertTrue(has(result(doc(target=EBU).replace(b'xml:lang="en"',b''),EBU),'profile-signal'))
    def test_profile_ebu_wrong_or_missing_timebase_errors(self):
        for value in (b'',b'ttp:timeBase="smpte"'): self.assertTrue(has(result(doc(target=EBU).replace(b'ttp:timeBase="media"',value),EBU),'profile-signal'))
    def test_profile_ebu_conforms_2014_warns_v10_and_2018_passes(self):
        r = result(doc(target=EBU,metadata='<ebuttm:conformsToStandard>urn:ebu:tt:distribution:2014-01</ebuttm:conformsToStandard>'),EBU); self.assertIn('v1.0',str(r)); self.assertTrue(has(result(doc(target=EBU,metadata=''),EBU),'profile-signal','warning')); self.assertEqual(result(doc(target=EBU),EBU)['status'],'ok')
    def test_time_imsc_frames_require_framerate_and_bounds(self):
        body='<p begin="00:00:05:12" end="00:00:06:00">x</p>'
        self.assertTrue(has(result(doc(body)), 'time-expr')); self.assertFalse(has(result(doc(body,attrs='ttp:frameRate="25" ttp:frameRateMultiplier="1000 1001"')),'time-expr')); self.assertTrue(has(result(doc(body,attrs='ttp:frameRate="10"')),'time-expr')); self.assertTrue(has(result(doc(body,attrs='ttp:frameRate="25" ttp:frameRateMultiplier="bad"')),'time-expr'))
    def test_time_imsc_ticks_require_tickrate(self):
        body='<p begin="0s" end="40t">x</p>'; self.assertTrue(has(result(doc(body)),'time-expr')); self.assertFalse(has(result(doc(body,attrs='ttp:tickRate="100"')),'time-expr'))
    def test_time_imsc_untimed_text_warns_8_1_29(self):
        self.assertTrue(has(result(doc('<p>x</p>')), 'time-expr', 'warning'))
        self.assertFalse(has(result(doc('<p>   </p>')), 'time-expr', 'warning'))
        self.assertFalse(has(result(doc('<p><span begin="1s" end="2s">x</span></p>')), 'time-expr', 'warning'))
        self.assertTrue(has(result(doc('<p><span xml:id="outer"><span begin="1s" end="2s">x</span></span></p>')), 'time-expr', 'warning'))
        self.assertTrue(has(result(doc('<p><span xml:id="outer"><span begin="1s" end="2s"><br/></span></span></p>')), 'time-expr', 'warning'))
    def test_time_ebu_grammar_hours_minutes_seconds_and_fraction(self):
        for v in ('0:00:05.000','00:60:00','00:00:60.001'): self.assertTrue(has(result(doc('<p begin="%s"/>'%v,target=EBU),EBU),'time-expr'))
        for v in ('00:00:60.000','100:00:00.000'): self.assertFalse(has(result(doc('<p begin="%s"/>'%v,target=EBU),EBU),'time-expr'))
        self.assertTrue(has(result(doc('<p begin="00:00:05.1234"/>',target=EBU),EBU),'time-expr','warning'))
    def test_time_ebu_dur_offset_and_frame_error(self):
        for a in ('dur="2s"','begin="5s"','begin="00:00:05:12"'): self.assertTrue(has(result(doc('<p %s/>'%a,target=EBU),EBU),'time-expr'))
    def test_time_ebu_p_and_descendant_span_timing_errors(self): self.assertTrue(has(result(doc('<p begin="00:00:01"><span end="00:00:02">x</span></p>',target=EBU),EBU),'time-expr'))
    def test_time_end_le_begin_and_zero_dur_both_targets(self):
        for target in (IMSC, EBU): self.assertTrue(has(result(doc('<p begin="00:00:06" end="00:00:05">x</p>',target=target),target),'time-expr'))
        self.assertTrue(has(result(doc('<p dur="0s"/>')),'time-expr'))
    def test_extent_missing_on_region_errors(self):
        for target in (IMSC, EBU): self.assertTrue(has(result(doc(region='<region/>',target=target),target),'region-extent'))
    def test_extent_imsc_px_requires_tt_extent(self): self.assertTrue(has(result(doc(region='<region tts:extent="10px 10px"/>')),'region-extent'))
    def test_extent_ebu_percent_only_and_nonempty_layout(self):
        for region in ('<region tts:extent="1536px 216px"/>',''): self.assertTrue(has(result(doc(region=region,target=EBU),EBU),'region-extent'))
    def test_geometry_exact_fit_and_out_of_bounds(self):
        self.assertFalse(has(result(doc(attrs='tts:extent="1920px 1080px"',region='<region tts:origin="192px 864px" tts:extent="1536px 216px"/>')),'region-geometry'))
        for origin,extent in (('50% 50%','60% 10%'),('-1% 0%','10% 10%')): self.assertTrue(has(result(doc(region='<region tts:origin="%s" tts:extent="%s"/>'%(origin,extent))),'region-geometry'))
    def test_geometry_tts_position_warns_and_skips_box(self):
        r=result(doc(region='<region tts:position="center bottom" tts:extent="80% 15%"/>')); self.assertTrue(has(r,'region-geometry','warning')); self.assertFalse(has(r,'region-geometry'))
    def test_geometry_imsc_overlap_simultaneous_vs_disjoint_and_touching(self):
        def check(y, second):
            regions='<region xml:id="a" tts:origin="0%% 80%%" tts:extent="10%% 10%%"/><region xml:id="b" tts:origin="0%% %s%%" tts:extent="10%% 10%%"/>'%y
            return result(doc('<p region="a" begin="5s" end="7s">a</p><p region="b" begin="%ss" end="9s">b</p>'%second,region=regions))
        overlap = check(85, 5)
        self.assertTrue(has(overlap, 'region-geometry'))
        self.assertIn('[5, 7)', str(overlap))
        self.assertFalse(has(check(85,7),'region-geometry')); self.assertFalse(has(check(90,5),'region-geometry'))
        regions = '<region xml:id="a" tts:extent="10% 10%" tts:backgroundColor="black"/><region xml:id="b" tts:extent="10% 10%" tts:backgroundColor="black"/>'
        self.assertIn('[0, +inf)', str(result(doc(region=regions))))
    def test_geometry_imsc_five_regions_limit_and_background_visibility(self):
        regions=''.join('<region xml:id="r%d" tts:origin="%d%% 0%%" tts:extent="10%% 10%%"/>'%(i,i*15) for i in range(5))
        body=''.join('<p region="r%d" begin="5s" end="7s">x</p>'%i for i in range(5))
        self.assertTrue(has(result(doc(body,region=regions)),'region-geometry')); self.assertFalse(has(result(doc(body.replace('<p region="r4" begin="5s" end="7s">x</p>',''),region=regions)),'region-geometry'))
        self.assertTrue(has(result(doc(body.replace('<p region="r4" begin="5s" end="7s">x</p>',''),region=regions.replace('xml:id="r4"','xml:id="r4" tts:backgroundColor="black"'))),'region-geometry'))
        for attr in ('tts:opacity="0"','tts:display="none"','tts:visibility="hidden"'): self.assertFalse(has(result(doc(body,region=regions.replace('xml:id="r4"','xml:id="r4" '+attr))),'region-geometry'))
        no_fifth = body.replace('<p region="r4" begin="5s" end="7s">x</p>', '')
        for color in ('rgba(0,0,0,.0)', 'rgba(0,0,0,0.0)', 'rgba(0,0,0,0)'):
            r = regions.replace('xml:id="r4"', 'xml:id="r4" tts:backgroundColor="%s"' % color)
            self.assertFalse(has(result(doc(no_fifth, region=r)), 'region-geometry'))
        r = regions.replace('xml:id="r4"', 'xml:id="r4" tts:backgroundColor="black" tts:showBackground="whenActive"')
        self.assertFalse(has(result(doc(no_fifth, region=r)), 'region-geometry'))
        styled_doc = doc(no_fifth, region=regions.replace('xml:id="r4"', 'xml:id="r4" style="bg"')).replace(
            b'<layout>', b'<styling><style xml:id="base" tts:backgroundColor="black"/><style xml:id="bg" style="base"/></styling><layout>'
        )
        self.assertTrue(has(result(styled_doc), 'region-geometry'))
        ebu_body = body.replace('begin="5s" end="7s"', 'begin="00:00:05" end="00:00:07"')
        self.assertFalse(has(result(doc(ebu_body, region=regions, target=EBU), EBU), 'region-geometry'))
    def test_extent_ebu_region_requires_origin(self):
        r = result(doc(region='<region xml:id="r" tts:extent="10% 10%"/>', target=EBU), EBU)
        self.assertTrue(any(f['check_id'] == 'region-extent' and 'tts:origin' in f['message'] for f in r['findings']))
        self.assertEqual(result(doc(region='<region xml:id="r" tts:origin="10% 80%" tts:extent="80% 20%"/>', target=EBU), EBU)['status'], 'ok')
        # IMSC keeps origin optional.
        self.assertEqual(result(doc(region='<region xml:id="r" tts:extent="10% 10%"/>'))['status'], 'ok')
    def test_extent_imsc_resolved_through_associated_styles(self):
        def styled(styles, region):
            return result(doc(region=region).replace(b'<layout>', ('<styling>%s</styling><layout>' % styles).encode()))
        box = '<style xml:id="box" tts:origin="10%% 80%%" tts:extent="%s"/>'
        ok = styled(box % '80% 10%', '<region xml:id="r" style="box"/>')
        self.assertEqual(ok['status'], 'ok')
        chained = styled('<style xml:id="base" tts:extent="80% 10%"/><style xml:id="box" style="base"/>', '<region xml:id="r" style="box"/>')
        self.assertFalse(has(chained, 'region-extent'))
        nested = styled('', '<region xml:id="r"><style tts:extent="80% 10%"/></region>')
        self.assertFalse(has(nested, 'region-extent'))
        outside = styled(box % '80% 30%', '<region xml:id="r" style="box"/>')
        self.assertTrue(any(f['check_id'] == 'region-geometry' and 'outside' in f['message'] for f in outside['findings']))
        self.assertTrue(has(styled(box % '1em 1em', '<region xml:id="r" style="box"/>'), 'region-extent'))
        self.assertTrue(has(styled('<style xml:id="box" tts:color="red"/>', '<region xml:id="r" style="box"/>'), 'region-extent'))
        # The region's own attribute wins over the referenced style.
        self.assertFalse(has(styled(box % '80% 30%', '<region xml:id="r" style="box" tts:extent="80% 10%"/>'), 'region-geometry'))
        # EBU-TT-D allows extent and origin only as region attributes.
        ebu = doc(region='<region xml:id="r" style="box"/>', target=EBU).replace(b'<layout>', ('<styling>%s</styling><layout>' % (box % '80% 10%')).encode())
        self.assertTrue(has(result(ebu, EBU), 'region-extent'))
    def test_geometry_imsc_initial_overrides_presentation_styles(self):
        regions = ''.join('<region xml:id="r%d" tts:origin="%d%% 0%%" tts:extent="10%% 10%%" tts:backgroundColor="black"/>' % (i, i * 15) for i in range(5))
        def run(initial, region_attrs=''):
            rs = regions.replace('tts:backgroundColor="black"/>', 'tts:backgroundColor="black" %s/>' % region_attrs) if region_attrs else regions
            return result(doc(region=rs).replace(b'<layout>', ('<styling>%s</styling><layout>' % initial).encode()))
        # Five empty opaque regions are presented by default.
        self.assertTrue(has(run(''), 'region-geometry'))
        for attr in ('tts:showBackground="whenActive"', 'tts:opacity="0"', 'tts:display="none"', 'tts:visibility="hidden"'):
            with self.subTest(initial=attr):
                self.assertFalse(has(run('<initial %s/>' % attr), 'region-geometry'))
        # A conditional initial is not applied unless its condition is the literal true.
        for cond in ('false', 'parameter("forced")', 'media("(min-width: 100px)")'):
            with self.subTest(condition=cond):
                self.assertTrue(has(run("<initial condition='%s' tts:display=\"none\"/>" % cond), 'region-geometry'))
        self.assertFalse(has(run('<initial condition="true" tts:display="none"/>'), 'region-geometry'))
        # A later initial element wins over an earlier one.
        self.assertTrue(has(run('<initial tts:showBackground="whenActive"/><initial tts:showBackground="always"/>'), 'region-geometry'))
        # A region's own specified value wins over the initial value.
        self.assertTrue(has(run('<initial tts:showBackground="whenActive"/>', 'tts:showBackground="always"'), 'region-geometry'))
        # An initial background colour makes empty regions without their own colour visible.
        plain = ''.join('<region xml:id="r%d" tts:origin="%d%% 0%%" tts:extent="10%% 10%%"/>' % (i, i * 15) for i in range(5))
        plain_doc = doc(region=plain)
        self.assertFalse(has(result(plain_doc), 'region-geometry'))
        self.assertTrue(has(result(plain_doc.replace(b'<layout>', b'<styling><initial tts:backgroundColor="black"/></styling><layout>')), 'region-geometry'))
    def test_banned_attr_imsc_rules(self):
        for d in (doc(attrs='ttp:displayAspectRatio="16 9" ittp:aspectRatio="16 9"'),doc('<font src="x"/>'),doc('<p tts:fontSize="1c"/>'),doc('<p tts:textShadow="a,b,c,d,e"/>')): self.assertTrue(has(result(d),'banned-attr'))
        self.assertFalse(has(result(doc('<p ebutts:linePadding="0.5c" tts:textShadow="rgba(0,0,0,0.5),a,b,c"/>')),'banned-attr'))
    def test_banned_attr_ebu_fontsize(self):
        for value in ('12px','0%','100% 120%'): self.assertTrue(has(result(doc('<p tts:fontSize="%s"/>'%value,target=EBU),EBU),'banned-attr'))
        self.assertFalse(has(result(doc('<p tts:fontSize="100%"/>',target=EBU),EBU),'banned-attr'))
    def test_committed_samples_cli_exit_codes(self):
        for f,target,code in [('valid-imsc13.ttml',IMSC,0),('valid-ebu-tt-d.ttml',EBU,0),('fail.ttml',IMSC,1),('fail-ebu-tt-d.ttml',EBU,1),('bad-xml.ttml',IMSC,2),('doctype.ttml',IMSC,2),('wrong-root.html',IMSC,2)]: self.assertEqual(cli(['--target',target,'samples/'+f])[0],code)
    def test_time_clipped_child_intervals_are_inactive_not_errors(self):
        clipped = doc('<p begin="6s" end="7s">x</p>').replace(b'<body>', b'<body end="5s">')
        self.assertEqual(result(clipped)['status'], 'ok')
        nested_clipped = doc('<div begin="6s" end="10s"><p begin="1s" end="2s">x</p></div>').replace(b'<body>', b'<body end="5s">')
        self.assertEqual(result(nested_clipped)['status'], 'ok')
        # A clipped cue does not activate its region or trigger an overlap error.
        regions = '<region xml:id="a" tts:origin="0% 80%" tts:extent="10% 10%"/><region xml:id="b" tts:origin="0% 85%" tts:extent="10% 10%"/>'
        no_overlap = doc('<div end="5s"><p region="a" begin="6s" end="7s">a</p></div><div end="10s"><p region="b" begin="6s" end="7s">b</p></div>', region=regions)
        self.assertEqual(result(no_overlap)['status'], 'ok')
        # Clipped child in EBU-TT-D is also inactive rather than an error.
        ebu_clipped = doc('<div end="00:00:05"><p begin="00:00:06" end="00:00:07">x</p></div>', target=EBU)
        self.assertEqual(result(ebu_clipped, EBU)['status'], 'ok')
        # Explicit empty intervals on the element itself still error.
        self.assertTrue(has(result(doc('<p end="0s">x</p>')), 'time-expr'))
        self.assertTrue(has(result(doc('<p begin="6s" end="5s">x</p>')), 'time-expr'))
    def test_extent_and_origin_imsc_root_relative_units_by_property_and_axis(self):
        # IMSC §8.1.19 permits only px or % for tts:origin (never rw/rh).
        for origin in ('10rw 10rh', '10rw 10%', '10% 10rh'):
            self.assertTrue(has(result(doc(region='<region xml:id="r" tts:origin="%s" tts:extent="10%% 10%%"/>' % origin)), 'region-extent'))
        # IMSC §8.1.15 prohibits horizontal rh and vertical rw on tts:extent, even with a px root extent.
        for extent in ('10rh 10rw', '10rh 10%', '10% 10rw'):
            self.assertTrue(has(result(doc(attrs='tts:extent="1920px 1080px"', region='<region xml:id="r" tts:extent="%s"/>' % extent)), 'region-extent'))
            self.assertTrue(has(result(doc(region='<region xml:id="r" tts:extent="%s"/>' % extent)), 'region-extent'))
        # Same property/axis rules apply to values arriving via associated styles.
        def styled(style_attrs):
            return result(doc(region='<region xml:id="r" style="box"/>').replace(
                b'<layout>', ('<styling><style xml:id="box" %s/></styling><layout>' % style_attrs).encode()
            ))
        self.assertTrue(has(styled('tts:origin="10rw 10rh" tts:extent="10% 10%"'), 'region-extent'))
        self.assertTrue(has(styled('tts:origin="0% 0%" tts:extent="10rh 10rw"'), 'region-extent'))
        # Valid same-axis rw/rh extent with %/px origin passes and participates in bounds checking.
        self.assertEqual(result(doc(region='<region xml:id="r" tts:origin="10% 10%" tts:extent="20rw 15rh"/>'))['status'], 'ok')
        self.assertTrue(has(result(doc(region='<region xml:id="r" tts:origin="90% 0%" tts:extent="20rw 10rh"/>')), 'region-geometry'))
