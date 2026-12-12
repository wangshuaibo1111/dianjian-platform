"""Tests for file parser utility."""
import pytest
import tempfile
import os
from pathlib import Path


class TestParseTxt:
    """Test plain text / markdown parsing."""

    def test_parse_simple_txt(self):
        """Should read a plain text file correctly."""
        from app.utils.file_parser import parse_file
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write("Hello, world!\nLine 2")
            f.flush()
            result = parse_file(f.name)
        os.unlink(f.name)
        assert result == "Hello, world!\nLine 2"

    def test_parse_markdown(self):
        """Should read a markdown file."""
        from app.utils.file_parser import parse_file
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", delete=False, encoding="utf-8"
        ) as f:
            f.write("# Title\n\n**Bold text**")
            f.flush()
            result = parse_file(f.name)
        os.unlink(f.name)
        assert "# Title" in result
        assert "**Bold text**" in result

    def test_parse_empty_txt(self):
        """Should handle empty files."""
        from app.utils.file_parser import parse_file
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write("")
            f.flush()
            result = parse_file(f.name)
        os.unlink(f.name)
        assert result == ""

    def test_parse_chinese_txt(self):
        """Should handle Chinese characters."""
        from app.utils.file_parser import parse_file
        content = "商品名称：iPhone 15\n价格：9999元\n描述：最新旗舰手机"
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write(content)
            f.flush()
            result = parse_file(f.name)
        os.unlink(f.name)
        assert "iPhone 15" in result
        assert "9999元" in result


class TestParseCsv:
    """Test CSV parsing."""

    def test_parse_simple_csv(self):
        """Should parse CSV into readable format."""
        from app.utils.file_parser import parse_file
        csv_content = "name,price,stock\nItem A,100,50\nItem B,200,30"
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            f.write(csv_content)
            f.flush()
            result = parse_file(f.name)
        os.unlink(f.name)
        assert "name | price | stock" in result
        assert "Item A | 100 | 50" in result
        assert "Item B | 200 | 30" in result

    def test_parse_csv_with_separator(self):
        """CSV output should include a separator line."""
        from app.utils.file_parser import parse_file
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8-sig"
        ) as f:
            f.write("col1,col2\nval1,val2")
            f.flush()
            result = parse_file(f.name)
        os.unlink(f.name)
        assert "---" in result or "|" in result


class TestParseJson:
    """Test JSON parsing."""

    def test_parse_dict_json(self):
        """Should parse JSON object into indented format."""
        from app.utils.file_parser import parse_file
        import json
        data = {"name": "Product A", "price": 100}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            f.flush()
            result = parse_file(f.name)
        os.unlink(f.name)
        assert "Product A" in result
        assert "100" in result

    def test_parse_list_json(self):
        """Should parse JSON array with record markers."""
        from app.utils.file_parser import parse_file
        import json
        data = [
            {"name": "Item A", "price": 100},
            {"name": "Item B", "price": 200},
        ]
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            f.flush()
            result = parse_file(f.name)
        os.unlink(f.name)
        assert "Item A" in result
        assert "Item B" in result


class TestParseValidation:
    """Test error handling during parsing."""

    def test_unsupported_extension(self):
        """Should raise error for unsupported file types."""
        from app.utils.file_parser import parse_file
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".xyz", delete=False, encoding="utf-8"
        ) as f:
            f.write("dummy")
            f.flush()
            file_path = f.name
        with pytest.raises(ValueError):
            parse_file(file_path)
        os.unlink(file_path)

    def test_nonexistent_file(self):
        """Should raise error for missing file."""
        from app.utils.file_parser import parse_file
        with pytest.raises(FileNotFoundError):
            parse_file("/nonexistent/path/file.txt")
