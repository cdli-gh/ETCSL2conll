#!/bin/bash
# call on ETCSL HTML files with *ASCII* transliteration (not *gcirc)
if echo $* | grep '^$'; then
	TMP=$0.tmp;
	if [ -e $TMP ]; then TMP=$0.`ls $0* | wc -l`.tmp; fi
	cat > $TMP;
else
	TMP=$*;
fi;

HOME=`echo $0 | sed s/'[^\/]*$'//g`./;

for file in $TMP; do
	iconv -f utf-8 -t utf-8 $file | 					# make sure it's utf-8
	perl -pe '
		s/[\r\n\t]+/ /gs;
		s/\&nbsp;/ /g;
		s/<[\/]*sub>//g;
		s/<sup>/{/g;
		s/<\/sup>/}/g;
		s/(<\/[^>]+>)/$1\n/g;' | \
	perl -pe '
		s/<[!][^>]*> *//g;
		s/<[\/]*(img)[^>]*>//g;
	' | \
	xmllint --recover --xmlout - 2>> $file.log | 		# valid xml (note that -html doesn't work)
	perl -pe '
		while(m/>[^<]*&lt;[\/]?su[pb]&gt;/) {
			s/(>[^<]*)&lt;([\/]?su[pb])&gt;/$1<$2>/g;	# restore escaped sub/sup elements
		};
		s/&lt;[\/]?sub&gt;//g;' |
	# xmllint --recover --xmlout - | \
	xsltproc $HOME/translit2conll.xsl -
done;