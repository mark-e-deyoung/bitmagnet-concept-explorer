package main

// Descriptor discovery is an advisory filename heuristic, never authority to acquire.
import (
	"bytes"
	"encoding/xml"
	"io"
	"path"
	"sort"
	"strings"
	"unicode"
	"unicode/utf8"
)

type descriptorCandidate struct {
	Index  int    `json:"index"`
	Path   string `json:"path"`
	Size   int64  `json:"size"`
	Kind   string `json:"kind"`
	Mode   string `json:"mode"`
	Length int64  `json:"length"`
	Reason string `json:"reason"`
}

func descriptorCandidates(m BTSEPreviewManifest) []descriptorCandidate {
	out := []descriptorCandidate{}
	for _, f := range m.Files {
		if f.Size <= 0 {
			continue
		}
		p := strings.ToLower(f.Path)
		ext := strings.TrimPrefix(path.Ext(p), ".")
		stem := strings.TrimSuffix(path.Base(p), path.Ext(p))
		kind := descriptorKind(p, ext)
		sample, proof := false, false
		for _, segment := range strings.Split(path.Dir(p), "/") {
			sample = sample || segment == "sample" || segment == "samples"
			proof = proof || segment == "proof"
		}
		for _, token := range strings.FieldsFunc(stem, func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) }) {
			sample = sample || token == "sample"
		}
		media := strings.Contains("|mkv|mp4|webm|avi|mov|wav|flac|mp3|ogg|m4a|", "|"+ext+"|") && ext != ""
		image := strings.Contains("|png|jpg|jpeg|webp|", "|"+ext+"|") && ext != ""
		switch {
		case ext == "nfo":
			kind = "nfo"
		case media && sample:
			kind = "sample_media"
		case image && (proof || sample):
			kind = "proof_or_sample_image"
		case image && (stem == "cover" || stem == "poster" || stem == "folder" || stem == "thumbnail"):
			kind = "artwork"
		case kind == "release_manifest":
			// Binary reconstruction manifests require dedicated format adapters.
		case kind == "":
			continue
		}
		c := descriptorCandidate{Index: f.Index, Path: f.Path, Size: f.Size, Kind: kind, Reason: "FILENAME_HINT_ONLY"}
		if kind == "sample_media" || kind == "proof_or_sample_image" || kind == "artwork" || kind == "release_manifest" {
			c.Mode = "FORMAT_AWARE_REQUIRED"
		} else {
			c.Mode = "FULL_DESCRIPTOR"
			c.Length = f.Size
			if f.Size > 4096 {
				c.Mode = "PREFIX_ONLY"
				c.Length = 4096
			}
		}
		out = append(out, c)
	}
	rank := map[string]int{"nfo": 0, "release_notes": 1, "documentation": 2, "checksum": 3, "track_listing": 4, "subtitle_sidecar": 5, "sample_media": 6, "artwork": 7, "proof_or_sample_image": 8, "release_manifest": 9}
	sort.SliceStable(out, func(i, j int) bool {
		a, b := out[i], out[j]
		if rank[a.Kind] != rank[b.Kind] {
			return rank[a.Kind] < rank[b.Kind]
		}
		if a.Size != b.Size {
			return a.Size < b.Size
		}
		return a.Index < b.Index
	})
	if len(out) > 60 {
		out = out[:60]
	}
	return out
}

type nfoObservation struct {
	Format   string            `json:"format"`
	Encoding string            `json:"encoding"`
	Coverage string            `json:"coverage"`
	Trust    string            `json:"trust"`
	Text     string            `json:"text"`
	Claims   map[string]string `json:"claims"`
}

// CP437 high half; control codes are displayed inertly, not interpreted as ANSI.
// Valid UTF-8 wins; CP437 fallback is explicitly heuristic.
const cp437High = "ÇüéâäàåçêëèïîìÄÅÉæÆôöòûùÿÖÜ¢£¥₧ƒáíóúñÑªº¿⌐¬½¼¡«»░▒▓│┤╡╢╖╕╣║╗╝╜╛┐└┴┬├─┼╞╟╚╔╩╦╠═╬╧╨╤╥╙╘╒╓╫╪┘┌█▄▌▐▀αßΓπΣσµτΦΘΩδ∞φε∩≡±≥≤⌠⌡÷≈°∙·√ⁿ²■ "

func decodeNFO(data []byte, full bool) nfoObservation {
	o := nfoObservation{Format: "TEXT", Encoding: "UTF8", Coverage: "PREFIX_ONLY", Trust: "SOURCE_CLAIMS_NOT_VERIFIED", Claims: map[string]string{}}
	if full {
		o.Coverage = "FULL_DESCRIPTOR"
	}
	if len(data) > 4096 {
		o.Format = "REJECTED_LIMIT"
		return o
	}
	data = bytes.TrimPrefix(data, []byte{0xef, 0xbb, 0xbf})
	if bytes.IndexByte(data, 0) >= 0 {
		o.Format = "BINARY_OR_UNSUPPORTED_ENCODING"
		return o
	}
	if utf8.Valid(data) {
		o.Text = string(data)
	} else {
		high := []rune(cp437High)
		var b strings.Builder
		for _, c := range data {
			if c < 128 {
				b.WriteByte(c)
			} else {
				b.WriteRune(high[int(c)-128])
			}
		}
		o.Text, o.Encoding = b.String(), "CP437_HEURISTIC"
	}
	o.Text = strings.Map(func(r rune) rune {
		if r == '\r' || r == '\n' || r == '\t' {
			return r
		}
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return '�'
		}
		return r
	}, o.Text)
	s := strings.TrimSpace(o.Text)
	if strings.HasPrefix(s, "https://") || strings.HasPrefix(s, "http://") {
		if !strings.ContainsAny(s, " \t\r\n") {
			o.Format = "URL_ONLY_INERT"
			return o
		}
	}
	// Partial XML is displayed but not parsed into authoritative fields.
	if strings.HasPrefix(s, "<") {
		o.Format = "XML_UNPARSED"
		if !full || o.Encoding != "UTF8" {
			return o
		}
		d := xml.NewDecoder(strings.NewReader(s))
		allowedRoot := map[string]bool{"movie": true, "tvshow": true, "episodedetails": true, "musicvideo": true, "album": true, "artist": true}
		allowedField := map[string]bool{"title": true, "originaltitle": true, "year": true, "genre": true, "plot": true, "runtime": true, "premiered": true}
		depth, roots := 0, 0
		field := ""
		var value strings.Builder
		claims := map[string]string{}
		duplicates := map[string]bool{}
		for {
			t, err := d.Token()
			if err == io.EOF {
				break
			}
			if err != nil {
				return o
			}
			switch x := t.(type) {
			case xml.Directive:
				return o
			case xml.StartElement:
				depth++
				if depth > 16 {
					return o
				}
				if depth == 1 {
					roots++
					if roots != 1 || x.Name.Space != "" || !allowedRoot[x.Name.Local] {
						return o
					}
				}
				if depth == 2 && x.Name.Space == "" && allowedField[x.Name.Local] {
					field = x.Name.Local
					value.Reset()
				} else if depth > 2 {
					field = ""
				}
			case xml.CharData:
				if depth == 0 && strings.TrimSpace(string(x)) != "" {
					return o
				}
				if depth == 2 && field != "" {
					value.Write(x)
				}
			case xml.EndElement:
				if depth == 2 && field != "" {
					if _, exists := claims[field]; exists {
						duplicates[field] = true
					}
					claims[field] = strings.TrimSpace(value.String())
					field = ""
				}
				depth--
			}
		}
		if depth != 0 || roots != 1 {
			return o
		}
		for k := range duplicates {
			delete(claims, k)
		}
		o.Format, o.Claims = "KODI_LIKE_XML", claims
		return o
	}
	o.Format = "RELEASE_TEXT"
	allowed := map[string]string{"title": "title", "resolution": "resolution", "video": "video", "audio": "audio", "runtime": "runtime", "language": "language", "subtitles": "subtitles", "source": "source"}
	duplicates := map[string]bool{}
	lines := strings.Split(strings.ReplaceAll(o.Text, "\r\n", "\n"), "\n")
	if !full && len(lines) > 0 {
		lines = lines[:len(lines)-1]
	}
	for _, line := range lines {
		k, v, ok := strings.Cut(line, ":")
		if canonical, yes := allowed[strings.ToLower(strings.TrimSpace(k))]; ok && yes {
			if _, exists := o.Claims[canonical]; exists {
				duplicates[canonical] = true
			}
			o.Claims[canonical] = strings.TrimSpace(v)
		}
	}
	for k := range duplicates {
		delete(o.Claims, k)
	}
	return o
}
