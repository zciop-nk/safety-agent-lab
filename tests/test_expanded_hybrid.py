import unittest
from expanded_hybrid import BM25,fuse
def hit(doc,content,category="equipment"):
    return {"document_id":doc,"page":1,"chunk_index":0,"content_type":"text","content":content,"category":category}
class HybridTests(unittest.TestCase):
    def test_bm25_scope_and_match(self):
        b=BM25([hit("a","VPN-01 오류"),hit("b","VPN-02 오류"),hit("c","VPN-01 오류","fall")])
        self.assertEqual([h["document_id"] for h in b.search("equipment","VPN-01")],["a","b"])
    def test_bm25_no_match(self):
        self.assertEqual(BM25([hit("a","helmet")]).search("equipment","unknown"),[])
    def test_fusion_common_hit(self):
        a,b,c=hit("a","a"),hit("b","b"),hit("c","c")
        self.assertEqual(fuse([[a,b],[c,b],[b]],2)[0]["document_id"],"b")
    def test_deduplicate(self):
        a=hit("a","a")
        self.assertEqual(len(fuse([[a,a],[a]])),1)
    def test_limit(self):
        self.assertEqual(len(fuse([[hit(str(i),str(i)) for i in range(9)]],5)),5)
