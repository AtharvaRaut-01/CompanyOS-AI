import unittest

from app.config import Settings
from app.services.document_chunking import chunk_extraction
from app.services.document_extraction import ExtractedLocation, ExtractionResult


def _overlap_token_count(previous_text: str, current_text: str) -> int:
    previous_tokens = previous_text.split()
    current_tokens = current_text.split()
    for token_count in range(min(len(previous_tokens), len(current_tokens)), 0, -1):
        if previous_tokens[-token_count:] == current_tokens[:token_count]:
            return token_count
    return 0


class DocumentChunkingTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            DOCUMENT_CHUNK_TARGET_TOKENS=4,
            DOCUMENT_CHUNK_OVERLAP_TOKENS=1,
            DOCUMENT_CHUNK_MIN_TOKENS=2,
            DOCUMENT_CHUNK_MAX_TOKENS=5,
        )

    def test_chunks_preserve_source_locations_and_bounded_overlap(self):
        result = ExtractionResult(
            text="one two three four five six seven eight",
            locations=(
                ExtractedLocation(
                    text="one two three four",
                    paragraph_number=1,
                    heading="Overview",
                ),
                ExtractedLocation(
                    text="five six seven eight",
                    paragraph_number=2,
                ),
            ),
            status="complete",
        )

        chunks = chunk_extraction(
            result,
            lambda text: len(text.split()),
            settings=self.settings,
        )

        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual([chunk.ordinal for chunk in chunks], list(range(len(chunks))))
        self.assertTrue(all(chunk.token_count <= 5 for chunk in chunks))
        self.assertEqual(chunks[0].text.split()[-1], chunks[1].text.split()[0])
        self.assertTrue(
            any(
                location["heading"] == "Overview"
                for chunk in chunks
                for location in chunk.structural_metadata["source_locations"]
            )
        )
        self.assertTrue(
            any(
                location["paragraph_number"] == 2
                for chunk in chunks
                for location in chunk.structural_metadata["source_locations"]
            )
        )

    def test_chunk_heading_is_set_when_all_source_locations_share_it(self):
        result = ExtractionResult(
            text="one two. three four.",
            locations=(
                ExtractedLocation(
                    text="one two. three four.",
                    paragraph_number=1,
                    heading="Overview",
                ),
            ),
            status="complete",
        )

        chunks = chunk_extraction(
            result,
            lambda text: len(text.split()),
            settings=Settings(
                DOCUMENT_CHUNK_TARGET_TOKENS=4,
                DOCUMENT_CHUNK_OVERLAP_TOKENS=0,
                DOCUMENT_CHUNK_MIN_TOKENS=2,
                DOCUMENT_CHUNK_MAX_TOKENS=5,
            ),
        )

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].heading, "Overview")
        self.assertEqual(
            chunks[0].structural_metadata["source_locations"][0]["heading"],
            "Overview",
        )

    def test_chunk_spanning_heading_sections_does_not_claim_one_heading(self):
        result = ExtractionResult(
            text="one two three four five six",
            locations=(
                ExtractedLocation(
                    text="one two three",
                    paragraph_number=1,
                    heading="Section One",
                ),
                ExtractedLocation(
                    text="four five six",
                    paragraph_number=2,
                    heading="Section Two",
                ),
            ),
            status="complete",
        )

        chunks = chunk_extraction(
            result,
            lambda text: len(text.split()),
            settings=Settings(
                DOCUMENT_CHUNK_TARGET_TOKENS=6,
                DOCUMENT_CHUNK_OVERLAP_TOKENS=0,
                DOCUMENT_CHUNK_MIN_TOKENS=2,
                DOCUMENT_CHUNK_MAX_TOKENS=8,
            ),
        )

        self.assertEqual(len(chunks), 1)
        self.assertIsNone(chunks[0].heading)
        self.assertEqual(
            [
                location["heading"]
                for location in chunks[0].structural_metadata["source_locations"]
            ],
            ["Section One", "Section Two"],
        )

    def test_chunk_preserves_section_and_subsection_source_headings(self):
        section_heading = "SECTION 3 — ACCESS CONTROL"
        subsection_heading = "3.1 Access Provisioning"
        result = ExtractionResult(
            text=(
                f"{section_heading}\n\n"
                "Access control applies to all employees.\n\n"
                f"{subsection_heading}\n\n"
                "Managers approve access requests."
            ),
            locations=(
                ExtractedLocation(
                    text=section_heading,
                    paragraph_number=1,
                    heading=section_heading,
                ),
                ExtractedLocation(
                    text="Access control applies to all employees.",
                    paragraph_number=2,
                    heading=section_heading,
                ),
                ExtractedLocation(
                    text=subsection_heading,
                    paragraph_number=3,
                    heading=subsection_heading,
                ),
                ExtractedLocation(
                    text="Managers approve access requests.",
                    paragraph_number=4,
                    heading=subsection_heading,
                ),
            ),
            status="complete",
        )

        chunks = chunk_extraction(
            result,
            lambda text: len(text.split()),
            settings=Settings(
                DOCUMENT_CHUNK_TARGET_TOKENS=30,
                DOCUMENT_CHUNK_OVERLAP_TOKENS=0,
                DOCUMENT_CHUNK_MIN_TOKENS=5,
                DOCUMENT_CHUNK_MAX_TOKENS=35,
            ),
        )

        self.assertEqual(len(chunks), 1)
        self.assertIsNone(chunks[0].heading)
        self.assertEqual(
            [
                location["heading"]
                for location in chunks[0].structural_metadata["source_locations"]
            ],
            [
                section_heading,
                section_heading,
                subsection_heading,
                subsection_heading,
            ],
        )
        self.assertIn(section_heading, chunks[0].text)
        self.assertIn(subsection_heading, chunks[0].text)

    def test_overlap_approaches_configured_target_at_sentence_and_word_boundaries(self):
        source_text = "one two three four. five six seven eight. nine ten eleven twelve. thirteen fourteen fifteen sixteen."
        result = ExtractionResult(
            text=source_text,
            locations=(ExtractedLocation(text=source_text, paragraph_number=1),),
            status="complete",
        )
        settings = Settings(
            DOCUMENT_CHUNK_TARGET_TOKENS=12,
            DOCUMENT_CHUNK_OVERLAP_TOKENS=5,
            DOCUMENT_CHUNK_MIN_TOKENS=2,
            DOCUMENT_CHUNK_MAX_TOKENS=17,
        )

        chunks = chunk_extraction(result, lambda text: len(text.split()), settings=settings)

        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual(_overlap_token_count(chunks[0].text, chunks[1].text), 5)
        self.assertTrue(all(chunk.token_count <= 17 for chunk in chunks))
        self.assertEqual([chunk.ordinal for chunk in chunks], list(range(len(chunks))))
        self.assertTrue(all(chunk.text.strip() for chunk in chunks))

    def test_overlap_never_exceeds_configured_cap(self):
        source_text = "one two three four. five six seven eight. nine ten eleven twelve. thirteen fourteen fifteen sixteen."
        result = ExtractionResult(
            text=source_text,
            locations=(ExtractedLocation(text=source_text, paragraph_number=1),),
            status="complete",
        )
        settings = Settings(
            DOCUMENT_CHUNK_TARGET_TOKENS=12,
            DOCUMENT_CHUNK_OVERLAP_TOKENS=3,
            DOCUMENT_CHUNK_MIN_TOKENS=2,
            DOCUMENT_CHUNK_MAX_TOKENS=15,
        )

        chunks = chunk_extraction(result, lambda text: len(text.split()), settings=settings)

        self.assertGreaterEqual(len(chunks), 2)
        for previous, current in zip(chunks, chunks[1:]):
            self.assertLessEqual(
                _overlap_token_count(previous.text, current.text),
                settings.DOCUMENT_CHUNK_OVERLAP_TOKENS,
            )
            self.assertLessEqual(current.token_count, settings.DOCUMENT_CHUNK_MAX_TOKENS)
        self.assertEqual([chunk.ordinal for chunk in chunks], list(range(len(chunks))))
        self.assertTrue(all(chunk.text.strip() for chunk in chunks))

    def test_overlap_splits_a_source_sentence_larger_than_the_budget(self):
        source_text = "one two three four five six seven eight. nine ten eleven twelve thirteen fourteen fifteen sixteen."
        result = ExtractionResult(
            text=source_text,
            locations=(ExtractedLocation(text=source_text, paragraph_number=1),),
            status="complete",
        )
        settings = Settings(
            DOCUMENT_CHUNK_TARGET_TOKENS=8,
            DOCUMENT_CHUNK_OVERLAP_TOKENS=3,
            DOCUMENT_CHUNK_MIN_TOKENS=2,
            DOCUMENT_CHUNK_MAX_TOKENS=11,
        )

        chunks = chunk_extraction(result, lambda text: len(text.split()), settings=settings)

        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual(_overlap_token_count(chunks[0].text, chunks[1].text), 3)
        self.assertTrue(all(chunk.token_count <= settings.DOCUMENT_CHUNK_MAX_TOKENS for chunk in chunks))
        self.assertTrue(all(chunk.text.strip() for chunk in chunks))
        self.assertEqual([chunk.ordinal for chunk in chunks], list(range(len(chunks))))

    def test_splits_oversized_unbroken_text_without_losing_characters(self):
        source_text = "abcdefghijk"
        result = ExtractionResult(
            text=source_text,
            locations=(ExtractedLocation(text=source_text, page_number=1),),
            status="complete",
        )

        chunks = chunk_extraction(
            result,
            len,
            settings=Settings(
                DOCUMENT_CHUNK_TARGET_TOKENS=4,
                DOCUMENT_CHUNK_OVERLAP_TOKENS=0,
                DOCUMENT_CHUNK_MIN_TOKENS=2,
                DOCUMENT_CHUNK_MAX_TOKENS=5,
            ),
        )

        self.assertEqual("".join(chunk.text for chunk in chunks), source_text)
        self.assertTrue(all(chunk.token_count <= 5 for chunk in chunks))

    def test_incomplete_or_blank_extraction_produces_no_chunks(self):
        self.assertEqual(
            chunk_extraction(
                ExtractionResult(text="ignored", locations=(), status="needs_ocr"),
                lambda text: len(text.split()),
                settings=self.settings,
            ),
            [],
        )
        self.assertEqual(
            chunk_extraction(
                ExtractionResult(text=" \n ", locations=(), status="complete"),
                lambda text: len(text.split()),
                settings=self.settings,
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
