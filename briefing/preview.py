"""User-triggered X Publish oEmbed text preview. Never stores responses or loads widget JS."""
from html.parser import HTMLParser
from urllib.parse import urlencode,urlsplit
import re,json
from .core import Invalid
from .events import parse_post
from .safeurl import fetch

class Excerpt(HTMLParser):
    def __init__(self,author,pid):
        super().__init__(convert_charrefs=True)
        self.author=author
        self.pid=pid
        self.quote=self.inside=self.date_link=False
        self.found=False
        self.text=[];self.date=[]
    def handle_starttag(self,tag,attrs):
        attr=dict(attrs)
        if tag in ('script','style','object','iframe','form','svg','img','video','audio'):
            raise Invalid('远端返回了额外内容')
        if tag=='blockquote' and 'twitter-tweet' in (attr.get('class') or '').split():
            self.quote=True;self.found=True
        if self.quote:
            if tag=='p':self.inside=True
            if tag=='br' and self.inside:self.text.append('\n')
            if tag=='a' and not self.inside:
                try:
                    author,pid=parse_post(attr.get('href'))
                    self.date_link=author.casefold()==self.author.casefold() and self.pid==pid
                except Invalid:self.date_link=False
    def handle_endtag(self,tag):
        if tag=='p':self.inside=False
        if tag=='a':self.date_link=False
        if tag=='blockquote':self.quote=self.inside=self.date_link=False
    def handle_data(self,data):
        if self.quote and self.inside:self.text.append(data)
        if self.quote and self.date_link:self.date.append(data)

def preview(url,transport=fetch):
    author,pid=parse_post(url)
    query=urlencode(dict(url='https://x.com/'+author+'/status/'+pid,omit_script='true',dnt='true',lang='zh-cn'))
    result=transport('https://publish.x.com/oembed?'+query,timeout=9,single_host='publish.x.com')
    if result['code']!=200 or len(result['body'])>131072 or not result['mime'].lower().startswith('application/json'):
        raise Invalid('预览暂不可用')
    obj=json.loads(result['body'])
    if not isinstance(obj,dict) or obj.get('type')!='rich' or obj.get('provider_name') not in ('Twitter','X'):
        raise Invalid('预览格式不符')
    posted_by,number=parse_post(obj.get('url'))
    if (posted_by.lower()!=author.lower() or number!=pid or
        not re.fullmatch(r'https://(?:www\.)?(?:x|twitter)\.com/'+re.escape(author)+r'/?',str(obj.get('author_url','')),re.I)):
        raise Invalid('预览作者或帖子编号不匹配')
    p=Excerpt(author,pid);p.feed(obj.get('html') or '');p.close()
    body=''.join(p.text).strip()
    date=''.join(p.date).strip()
    if not p.found or not body or len(body)>12000 or not date or len(date)>80 or not re.search(r'\d',date):
        raise Invalid('缺少正文或日期')
    if re.search(r'(?i)log in to x|something went wrong|rate limit exceeded|this post (?:was deleted|is unavailable)|登录以继续|人机验证|超出速率限制|帖子已删除|无法查看此帖子',body):
        raise Invalid('无法核实原帖')
    return dict(body=body,date=date,author=author,post_id=pid)
