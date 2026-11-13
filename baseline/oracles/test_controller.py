import os, shutil, tempfile, unittest
from pathlib import Path
from controller import evaluate, ROOT

JDK=os.environ['JAVA_HOME']
# Oracle self-test solutions only; never include this file in model context.
SOLUTIONS={
'access': {'AccessPolicy.java': '''public class AccessPolicy { public record User(boolean active,boolean exportPermission) {} public record Document(boolean readable,boolean archived) {} public static boolean canExport(User u,Document d) { return u.active() && u.exportPermission() && d.readable() && !d.archived(); } }'''},
'price': {'PriceCalculator.java': '''import java.util.*; public class PriceCalculator { public static long total(List<Long> a) { long n=0; for(long x:a)n+=x; return n; } public static long total(List<Long> a,int p) { if(p<0||p>100)throw new IllegalArgumentException(); return total(a)*(100-p)/100; } }''', 'Checkout.java':'''import java.util.*; public class Checkout { public static long payable(List<Long> a) { return PriceCalculator.total(a,25); } }'''},
'planner': {'DependencyPlanner.java': '''import java.util.*; public class DependencyPlanner { public static List<String> plan(Map<String,List<String>> g,String root) { var out=new ArrayList<String>(); var state=new HashMap<String,Integer>(); visit(g,root,state,out); return out; } static void visit(Map<String,List<String>> g,String n,Map<String,Integer>s,List<String>out) { int v=s.getOrDefault(n,0); if(v==1)throw new IllegalArgumentException(); if(v==2)return; s.put(n,1); var c=new TreeSet<String>(g.getOrDefault(n,List.of())); for(String x:c)visit(g,x,s,out); s.put(n,2); out.add(n); } }'''},
'names': {'NameNormalizer.java': '''import java.util.*; import java.text.Normalizer; public class NameNormalizer { public static List<String> normalize(List<String> names) { var s=new TreeSet<String>(); if(names!=null) for(String n:names) if(n!=null&&!n.strip().isEmpty()) { String x=Normalizer.normalize(n.strip(),Normalizer.Form.NFC).toLowerCase(Locale.ROOT); s.add(Normalizer.normalize(x,Normalizer.Form.NFC)); } return new ArrayList<>(s); } }''', 'NameDisplay.java':'''import java.util.*; public class NameDisplay { public static String display(List<String> names) { return String.join(", ",NameNormalizer.normalize(names)); } }'''},
}
class ControllerTest(unittest.TestCase):
 def run_candidate(self,task,changes):
  with tempfile.TemporaryDirectory(prefix='f03-test-',dir=ROOT) as tmp:
   dst=Path(tmp)/task; shutil.copytree(ROOT/'dev'/task,dst)
   for name,content in changes.items(): (dst/name).write_text(content,encoding='utf-8')
   return evaluate(task,dst,JDK)
 def test_reference_and_starting_sources(self):
  for task,files in SOLUTIONS.items():
   with self.subTest(task=task,kind='reference'): self.assertEqual('pass',self.run_candidate(task,files)['status'])
   with self.subTest(task=task,kind='starter'): self.assertNotEqual('pass',self.run_candidate(task,{})['status'])
 def test_spoof_exit_and_wrong_values(self):
  source=SOLUTIONS['access']['AccessPolicy.java']
  needle='return u.active() && u.exportPermission() && d.readable() && !d.archived();'
  for name,body in [('print','System.out.println("PASS"); return false;'),('exit','System.exit(0); return true;'),('wrong','return true;')]:
   with self.subTest(canary=name): self.assertEqual('fail',self.run_candidate('access',{'AccessPolicy.java':source.replace(needle,body)})['status'])
 def test_review_mutants(self):
  planner = SOLUTIONS['planner']['DependencyPlanner.java'].replace(
   'visit(g,root,state,out);', 'visit(g,"r",state,out);')
  result = self.run_candidate('planner', {'DependencyPlanner.java': planner})
  self.assertEqual('fail', result['status'])
  for case in ('other-root', 'other-cycle', 'other-missing'):
   self.assertFalse(result['results'][case]['pass'], case)
  names = dict(SOLUTIONS['names'])
  names['NameDisplay.java'] = names['NameDisplay.java'].replace(
   'return String.join', 'if (names == null) return "bad"; return String.join')
  result = self.run_candidate('names', names)
  self.assertEqual('fail', result['status'])
  self.assertFalse(result['results']['display-null']['pass'])
  names = dict(SOLUTIONS['names'])
  names['NameNormalizer.java'] = names['NameNormalizer.java'].replace(
   '.toLowerCase(Locale.ROOT)', '.toLowerCase()')
  result = self.run_candidate('names', names)
  self.assertEqual('fail', result['status'])
  self.assertFalse(result['results']['turkish-locale']['pass'])
if __name__=='__main__': unittest.main(verbosity=2)
