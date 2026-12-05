import base64,csv,io,json,sqlite3,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image
from scene_store import Drafts, SceneStore, Expired, NotFound, PREFIX, PAGE_SIZE

class HistoryTest(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'sub/history.sqlite3'
        self.store=SceneStore(self.path)
        self.drafts=Drafts()
        img=io.BytesIO();Image.new('RGB',(32,48)).save(img,'JPEG')
        self.img=img.getvalue()
        self.box=dict(label='apple_piece',confidence=.735,xyxy=[0.,.25,1.,.7])
        self.result=dict(preview=PREFIX+base64.b64encode(self.img).decode(),model='unit',config_sha256='hash',
                         threshold=.24,piece_threshold=.1,size=[32,48],source_size=[64,96],boxes=[self.box])
    def payload(self,**kw):
        return dict(name='Проба, фото.jpg',draft_id=self.drafts.put(dict(self.result,**kw)))
    def save(self,p=None):
        return self.store.save(self.drafts,p if p is not None else self.payload())
    def test_saved_snapshot(self):
        payload=dict(self.payload(),boxes=[],include_pieces=False,portion_g={'apple':130.5})
        sid=self.save(payload)
        store=SceneStore(self.path)
        record=store.records([sid])[0]
        self.assertEqual(record['boxes'],[self.box])
        self.assertEqual(record['counts']['apple'],0)
        self.assertEqual(record['counts']['apple_piece'],1)
        self.assertEqual(record['portion_g'],payload['portion_g'])
        self.assertEqual(store.image(sid),self.img)
        self.assertTrue(record['saved_at'].endswith('+00:00'))
    def test_simultaneous_saves(self):
        p=self.payload()
        with ThreadPoolExecutor(4) as pool:ids=list(pool.map(self.save,[p]*8))
        self.assertEqual(len(set(ids)),1)
        self.assertEqual(self.store.save(Drafts(),p),ids[0])
        self.assertEqual(self.store.page(1)['total'],1)
    def test_rollback(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.save(self.payload(boxes=[self.box,dict(self.box,confidence=1.1)]))
        self.assertEqual(self.store.records(),[])
    def test_expiry_and_eviction(self):
        self.drafts=Drafts(limit=1)
        p=self.payload();self.payload()
        with self.assertRaises(Expired):self.save(p)
        self.drafts=Drafts(ttl=0)
        with self.assertRaises(Expired):self.save()
    def test_pages_and_selection(self):
        ids=[self.save() for i in range(PAGE_SIZE+1)]
        self.assertEqual(len(self.store.page(1)['records']),PAGE_SIZE)
        self.assertEqual(self.store.page(2)['records'][0]['id'],ids[0])
        exported=json.loads(self.store.export('json',[ids[0],ids[-1],ids[0]]))['scenes']
        self.assertEqual([r['id'] for r in exported],[ids[-1],ids[0]])
    def test_bad_metadata(self):
        for val in (float('nan'),float('inf'),-1,True,'5'):
            with self.assertRaises(ValueError):self.save(dict(self.payload(),portion_g={'pear':val}))
    def test_missing_selection(self):
        with self.assertRaises(NotFound):self.store.export('csv',[self.save(),400])
        for ids in ([],[False],[0],['1']):
            with self.assertRaises(ValueError):self.store.export('json',ids)
    def test_csv_negative_and_spreadsheet_name(self):
        sid=self.save(dict(self.payload(boxes=[]),name='=имя,пример'))
        text=self.store.export('csv',[sid]).decode('utf-8-sig')
        row,=list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(row['name'],"'=имя,пример")
        self.assertEqual(row['label'],'')
        self.assertEqual(row['apple'],'0')

