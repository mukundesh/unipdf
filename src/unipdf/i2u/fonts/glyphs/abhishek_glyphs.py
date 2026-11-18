from unipdf.i2u.langs import marathi
from .mangal_glyphs import MangalGlyphs

class AbhishekGlyphs(MangalGlyphs):
    '''The text of a pdf set in FourCMRAbhishek whose ToUnicode map has been
       repaired by tools/fix_tounicode.py, from FOURCMR_ABHISHEK.

       The map such a pdf carries hands each glyph the characters of the
       cluster it was first drawn in, so a letter that two glyphs share is
       said twice and a glyph that nothing was left for is said not at all:
       विधानसभा extracts as वि¦धानसभा, the va being handed nothing and
       written as its own glyph id. fonts/marathi/abhishek.py reads that text
       as it is, dropping the second copies, and cannot bring back what the
       map never said. The repair hands every glyph what it draws instead,
       so what is left is the order the glyphs are drawn in, and there this
       font is Mangal: matra_i in front of its consonant, the reph behind
       its syllable, a sign that carries the reph or the anusvar as one
       glyph (ेर्, ंर्, ें) - so the passes of Mangal put it right.

       What this font asks for on top of Mangal:

       - the half forms of a conjunct with a rakar, त्र् of मंत्र्यांनी and
         द्र् of दारिद्र्य, are one glyph each. Read a character at a time
         they end in र् and are taken for a reph, which jumps to the head of
         the syllable: मंर्त्यांनी. They are tokens of their own here.
       - the glyphs the repair has no reading for - glyph 0, and the blank
         glyph the bold face ends its masthead with - come out as U+FFFD,
         õ or NUL and are dropped, as fonts/marathi/abhishek.py drops them.
    '''

    SPACER_GLYPHS = ('�', 'õ', '\x00')

    def get_lexer(self):
        # the tokens of the lexer are those of the languages, so this
        # font's own are added before it is built
        if not any(isinstance(o, marathi.AbhishekGlyphs) for o in self.langobjs):
            self.langobjs.append(marathi.AbhishekGlyphs())
        return MangalGlyphs.get_lexer(self)

    def extra_glyphs(self):
        lang  = marathi.AbhishekGlyphs()
        rules = {name: [ustr] for name, ustr in lang.tokendict.items() \
                              if name != 'SPACER'}
        rules['SPACER'] = list(self.SPACER_GLYPHS)
        return rules
