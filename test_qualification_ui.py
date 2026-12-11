import unittest
from unittest.mock import patch,Mock
import qualification_ui as q

class QualificationUiTests(unittest.TestCase):
    def test_authenticated_read_only_endpoint(self):
        response=Mock(status_code=200)
        response.json.return_value=[{'evidence':{'qualification':{'version':1}}}]
        with patch.object(q.requests,'get',return_value=response) as get:
            self.assertEqual(q.load_qualification.__wrapped__('https://example.supabase.co','sb_secret_test'),{'version':1})
            self.assertEqual(get.call_args.kwargs['params']['component'],'eq.futures-data')
            self.assertFalse(get.call_args.kwargs['allow_redirects'])
    def test_missing_report_does_not_qualify(self):
        with patch.object(q,'load_qualification',return_value=None),patch.object(q,'st') as st:
            q.render_qualification('x','y')
            st.info.assert_called_once()
            st.dataframe.assert_not_called()
    def test_invalid_timestamp_fails_closed(self):
        with patch.object(q,'load_qualification',return_value={'version':1,'execution_authorized':False,'as_of_ms':'bad'}),patch.object(q,'st') as st:
            q.render_qualification('x','y')
            st.warning.assert_called_once()
            st.dataframe.assert_not_called()
    def test_incomplete_report(self):
        with patch.object(q,'load_qualification',return_value={'version':1,'execution_authorized':False,'as_of_ms':int(q.time.time()*1000),'rows':[]}),patch.object(q,'st') as st:
            q.render_qualification('x','y')
            st.warning.assert_called_once()
            st.dataframe.assert_not_called()

    def test_compact_report_decode(self):
        wire=dict(version=2,execution_authorized=False,as_of_ms=123,checkpoint_count=2,
            keys=['fresh_trades','rest_trade_agreement'],
            rows=[[s,m,1,2,{'0':[1,2000,2000],'1':[0,1,1,.98,300,.206549]},[1,2,3,4,5],1]
                  for s in ('MES','MNQ') for m in ('trade','candle','hybrid')])
        result=q.decode_report(wire)
        self.assertEqual(len(result['rows']),6)
        self.assertEqual(result['rows'][0]['checks']['rest_trade_agreement']['rate'],1)
        self.assertFalse(result['rows'][0]['statistical_pass'])
        self.assertFalse(result['execution_authorized'])

    def test_diagnostic_and_quote_provenance_validation(self):
        wire=dict(version=2,execution_authorized=False,as_of_ms=123,checkpoint_count=2,
            keys=['fresh_trades'],rows=[[s,m,0,1,{'0':[0,0,2000]},[0]*5,0]
                   for s in ('MES','MNQ') for m in ('trade','candle','hybrid')],
            diagnostics={'MNQ':[1,1,1,0,1,1,0,2,0,0]},quote_evidence={'MNQ':[1,2,0,0,0,0,3]},holiday_review=False)
        result=q.decode_report(wire)
        self.assertEqual(result['diagnostics']['MNQ'][0],1)
        self.assertEqual(result['quote_evidence']['MNQ'][6],3)
        self.assertFalse(result['holiday_review'])
        wire['quote_evidence']['MNQ'][0]=-1
        with self.assertRaises(ValueError):q.decode_report(wire)
