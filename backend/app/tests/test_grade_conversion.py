from django.test import SimpleTestCase

from unittest.mock import patch

from app.models import FinalGradeSummary, convert_score_to_utc_grade


class UTCGradeConversionTests(SimpleTestCase):
    def test_all_k59_grade_boundaries(self):
        cases = (
            (9.5, (4.0, "A+", "Giỏi", True)),
            (8.5, (3.8, "A", "Giỏi", True)),
            (8.0, (3.5, "B+", "Khá", True)),
            (7.0, (3.0, "B", "Khá", True)),
            (6.0, (2.5, "C+", "Trung bình", True)),
            (5.5, (2.0, "C", "Trung bình", True)),
            (4.5, (1.5, "D+", "Trung bình yếu", True)),
            (4.0, (1.0, "D", "Trung bình yếu", True)),
            (2.0, (0.5, "F+", "Kém", False)),
            (0.0, (0.0, "F", "Kém", False)),
        )
        for score, expected in cases:
            with self.subTest(score=score):
                self.assertEqual(convert_score_to_utc_grade(score), expected)

    def test_incomplete_components_do_not_create_a_misleading_final_grade(self):
        summary = FinalGradeSummary(
            supervisor_score=9.0,
            reviewer_score=9.0,
            council_avg_score=None,
            final_score_10=4.5,
            final_score_4=1.5,
            final_letter_grade="D+",
        )
        with patch.object(summary, "save"):
            summary.calculate_and_save()
        self.assertIsNone(summary.final_score_10)
        self.assertIsNone(summary.final_score_4)
        self.assertIsNone(summary.final_letter_grade)
