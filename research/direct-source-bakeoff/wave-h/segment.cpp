// Actual ICU dictionary/rule word segmentation. No network.
#include <unicode/brkiter.h>
#include <unicode/unistr.h>
#include <unicode/locid.h>
#include <unicode/ubrk.h>
#include <iostream>
#include <memory>
#include <string>
int main(int argc,char** argv){
 if(argc!=3) return 2;
 UErrorCode status=U_ZERO_ERROR;
 std::unique_ptr<icu::BreakIterator> it(icu::BreakIterator::createWordInstance(icu::Locale(argv[1]),status));
 if(U_FAILURE(status)||!it){std::cerr<<u_errorName(status);return 1;}
 icu::UnicodeString s=icu::UnicodeString::fromUTF8(argv[2]); it->setText(s);
 for(int32_t a=it->first(),b=it->next();b!=icu::BreakIterator::DONE;a=b,b=it->next()){
   if(it->getRuleStatus()>=UBRK_WORD_NONE_LIMIT){std::string out;s.tempSubStringBetween(a,b).toUTF8String(out);std::cout<<out<<"\n";}
 }
}
