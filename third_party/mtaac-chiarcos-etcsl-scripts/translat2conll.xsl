<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet xmlns:xsl="http://www.w3.org/1999/XSL/Transform" 
      xmlns:xs="http://www.w3.org/2001/XMLSchema"
      exclude-result-prefixes="xs"
      version="1.0">

    <xsl:output method="text"/>
    
    <!-- ETCSL transliteration html2conll -->
    <xsl:template match="/">
        <xsl:for-each select="//h2[1]">
            <xsl:text># </xsl:text>
            <xsl:value-of select="normalize-space(.//text())"/>
            <xsl:text>&#10;&#10;</xsl:text>
            <xsl:for-each select="./following-sibling::table[1]/tr">
                <xsl:text># </xsl:text>
                <xsl:value-of select="td[1]/a/@name"/>
                <xsl:text>&#10;</xsl:text>
                <xsl:for-each select="td[2]//span[count(text()[1])=1][string(@class)!='note'][count(span[1])=0]">
                    <xsl:variable name="word">
                        <xsl:apply-templates/>
                    </xsl:variable>
                    <xsl:variable name="annotation" select="substring-before(substring-after(@onMouseover,&quot;&apos;&quot;),&quot;&apos;&quot;)"/>
                    <xsl:variable name="lemma" select="substring-before($annotation,' (')"/>
                    <xsl:variable name="pos" select="substring-before(substring-after($annotation,' ('),')')"/>
                    <xsl:variable name="gloss" select="substring-after(substring-after($annotation,' ('),') ')"/>
                    <xsl:variable name="class">
                        <xsl:if test="name(..)='span'">
                            <xsl:value-of select="../@class"/>
                        </xsl:if>
                    </xsl:variable>
                    
                    <xsl:value-of select="count(./ancestor-or-self::span[last()]/preceding-sibling::span)+1"/>
                    <xsl:text>&#9;</xsl:text>
                    <xsl:value-of select="$word"/>
                    <xsl:text>&#9;</xsl:text>
                    <xsl:value-of select="$lemma"/>
                    <xsl:if test="$lemma=''">_</xsl:if>
                    <xsl:text>&#9;</xsl:text>
                    <xsl:value-of select="$pos"/>
                    <xsl:if test="$pos=''">_</xsl:if>
                    <xsl:text>&#9;</xsl:text>
                    <xsl:value-of select="$gloss"/>
                    <xsl:if test="$gloss=''">_</xsl:if>
                    <xsl:text>&#9;</xsl:text>
                    <xsl:value-of select="$class"/>
                    <xsl:if test="$class=''">_</xsl:if>
                    <xsl:text>&#10;</xsl:text>
                </xsl:for-each>
                <xsl:text>&#10;</xsl:text>
            </xsl:for-each>
            <xsl:text>&#10;</xsl:text>
        </xsl:for-each>
    </xsl:template>
    
    <xsl:template match="span//text()">
        <xsl:value-of select="normalize-space(.)"/>
    </xsl:template>
    
    <xsl:template match="span//sup">
        <xsl:text>{</xsl:text>
            <xsl:apply-templates/>
        <xsl:text>}</xsl:text>
    </xsl:template>
    
    <xsl:template match="span//sub">
        <xsl:apply-templates/>
    </xsl:template>
</xsl:stylesheet>
