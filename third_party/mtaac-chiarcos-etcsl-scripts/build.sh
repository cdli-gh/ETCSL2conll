#!/bin/bash
wget -F -r -np -nc http://etcsl.orinst.ox.ac.uk/cgi-bin/etcsl.cgi?text=all#

# exec on the shell

# (1) transliteration
# rm etcsl.orinst.ox.ac.uk/cgi-bin/*gcirc*
# cp etcsl.orinst.ox.ac.uk/cgi-bin/etcsl*rit*\.1 first-liners/
# for file in first-liners/*; do mv $file `echo $file | sed -e s/'.*='//g -e s/'\.1$'//` & done
# for file in first-liners/*; do bash html2conll/translit2conll.sh $file >$file.conll; fi; echo $file 1>&2; done
# manually removed all conll files smaller than 1000B, most of these had extraction errors
# mv first-liners/*conll conll;
# for file in conll/c*.*.conll; do mv $file `echo $file | sed s/'\..*\.conll'/'\.conll'/g`; done

# (2) translation
# mv etcsl.orinst.ox.ac.uk/cgi-bin/etcsl.cgi*lineid=t* translat/
# for file in translat/*; do mv $file `echo $file | sed s/'[^\/]*lineid=\(t[0-9a-z]*\)\..*'/'\1'/g`.html; done
# for file in translat/*.html; do w3m $file | egrep -A 999999 -m 1 '━━━━━━━' | egrep -v '━━━━━━━' > `echo $file |sed s/'html$'/'txt'/`; done
