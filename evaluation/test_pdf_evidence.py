import tempfile
import unittest
from pathlib import Path
from reportlab.pdfgen import canvas
from evaluation.pdf_evidence import index_pdfs, documents, passages, selected_passages, original_pdf, evidence_matches


class PdfEvidenceTests(unittest.TestCase):
    def test_real_pdf_extraction_deduplication_and_change_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); uploads = root/'backend'/'Uploads'; uploads.mkdir(parents=True)
            path = uploads/'original.pdf'
            c = canvas.Canvas(str(path)); c.drawString(30,750,'Actual first page source text.'); c.showPage(); c.drawString(30,750,'Actual final order on second page.'); c.save()
            (uploads/'copy.pdf').write_bytes(path.read_bytes())
            db = root/'evidence.sqlite'
            report = index_pdfs(root, db)
            self.assertEqual(report['files_found'],2); self.assertFalse(report['errors'])
            docs = documents(db); self.assertEqual(len(docs),1); self.assertEqual(docs[0]['pages'],2)
            page = passages(docs[0]['id'],query='final order',db_path=db)['items'][0]
            self.assertEqual(page['page'],2)
            self.assertIn('Actual final order',page['text'])
            selected = selected_passages([page['id']], db)
            self.assertEqual(selected[0]['sha256'],docs[0]['sha256'])
            self.assertTrue(original_pdf(docs[0]['id'],root,db).is_file())
            self.assertEqual(index_pdfs(root,db)['cached'],2)
            with self.assertRaises(ValueError): selected_passages(['invented-passage'],db)

    def test_generated_answer_is_not_used_to_guess_source_matches(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(evidence_matches({'response':'An answer without source evidence'},Path(directory)/'evidence.sqlite'),[])
