// Build with Windows .NET Framework 4 csc, x64, optimized. No files or labels as inputs.
using System;
using System.Diagnostics;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
class Bayes {
    const int M=64;
    static ulong state;
    static double Next() {
        unchecked {
            ulong z=(state+=0x9E3779B97F4A7C15UL);
            z=(z^(z>>30))*0xBF58476D1CE4E5B9UL;
            z=(z^(z>>27))*0x94D049BB133111EBUL;
            return ((z^(z>>31))>>11)*(1.0/9007199254740992.0);
        }
    }
    static int[][] rows;
    static ulong[] cols;
    static int[] id=new int[M],sz=new int[M],candidate=new int[M];
    static ulong[] mask=new ulong[M],edges=new ulong[M],reach=new ulong[M];
    static Dictionary<ulong,int> memo=new Dictionary<ulong,int>();
    static int Count(ulong bm,int a){
        int k;
        if(memo.TryGetValue(bm,out k))return k;
        int[] pick=rows[a];
        for(int j=0;j<rows.Length;j++) if((bm&(1UL<<j))!=0 && rows[j].Length<pick.Length)pick=rows[j];
        k=0;
        for(int j=0;j<pick.Length;j++)if((cols[pick[j]]&bm)==bm)k++;
        if(k<=0)throw new Exception("Infeasible block");
        if(memo.Count<130000)memo.Add(bm,k);
        return k;
    }
    // Group by sampled identity. A forced reassignment is feasible iff its displaced
    // owner can reach a free ID or the original ID along an alternating path.
    static int MinSupported(int[] history,int off,int n){
        int b=0;
        for(int i=0;i<n;i++){
            int x=history[off+i], j=0;
            while(j<b && id[j]!=x)j++;
            if(j==b){id[b]=x;mask[b]=0;candidate[b]=i;b++;}
            mask[j]|=1UL<<i;
        }
        int min=Int32.MaxValue;
        for(int i=0;i<b;i++){
            int c=Count(mask[i],candidate[i]);sz[i]=c;
            if(c==1)return 1;
            if(c<min) min=c;
        }
        if(min>=b)return min;
        ulong free=0;
        for(int i=0;i<b;i++){
            ulong e=0;int taken=0;
            for(int j=0;j<b;j++)if((cols[id[j]]&mask[i])==mask[i]){e|=1UL<<j;taken++;}
            reach[i]=edges[i]=e;
            if(sz[i]>taken)free|=1UL<<i;
        }
        if(free==(b==64?ulong.MaxValue:(1UL<<b)-1))return min;
        for(int i=0;i<b;i++){
            ulong f=1UL<<i;ulong a=reach[i];
            for(int j=0;j<b;j++)if((reach[j]&f)!=0)reach[j]|=a;
        }
        for(int i=0;i<b;i++){
            int k=sz[i];ulong accept=free|(1UL<<i);
            for(int j=0;j<b;j++)if((edges[i]&(1UL<<j))!=0 && (reach[j]&accept)==0)k--;
            if(k<1)throw new Exception("Lost witness");
            if(k<min)min=k;
        }
        return min;
    }
    static string F(double v){return v.ToString("R",CultureInfo.InvariantCulture);}
    static string Run(string line){
        Stopwatch timer=Stopwatch.StartNew();
        string[] a=line.Split('|');
        int N=int.Parse(a[0]);state=N==0?0:ulong.Parse(a[1]);double eta=double.Parse(a[2]);int n=a.Length-3;
        if(n>64||n==0||eta<=0)throw new Exception("bad arguments");
        rows=new int[n][];int max=0;memo.Clear();
        for(int t=0;t<n;t++){
            rows[t]=Array.ConvertAll(a[t+3].Split(','),int.Parse);
            foreach(int i in rows[t]) if(i>max)max=i;
        }
        cols=new ulong[max+1];
        for(int t=0;t<n;t++){
            foreach(int i in rows[t])cols[i]|=1UL<<t;
            memo[1UL<<t]=rows[t].Length;
        }
        int[] H=new int[N*n],copy=new int[N*n], prev=new int[M];
        double[] weights=new double[N],pair=new double[M];
        for(int j=0;j<N;j++)weights[j]=1.0/N;
        StringBuilder sb=new StringBuilder();
        if(N==0){int[] test=Array.ConvertAll(a[1].Split(','),int.Parse);return MinSupported(test,0,n).ToString();}
        for(int t=0;t<n;t++){
            int[] s=rows[t];double baseMass=eta*s.Length;
            double mass=0,square=0,r1=0,r3=0,r5=0;
            Array.Clear(pair,0,t);
            ulong active=1UL<<t;
            for(int j=0;j<N;j++){
                int off=j*n,k=0;
                for(int i=0;i<t;i++){
                    int x=H[off+i];
                    if((cols[x]&active)!=0)prev[k++]=x;
                }
                double z=baseMass+k;
                double u=Next()*z;
                int choice=u<k?prev[(int)u]:s[(int)(Next()*s.Length)];
                H[off+t]=choice;
                double v=weights[j]*z;
                weights[j]=v; mass+=v;square+=v*v;
                for(int i=0;i<t;i++)if(H[off+i]==choice)pair[i]+=v;
                int min=MinSupported(H,off,t+1);
                if(min<=1)r1+=v;
                if(min<=3)r3+=v;
                if(min<=5)r5+=v;
            }
            if(!(mass>0))throw new Exception("Zero mass");
            if(t>0)sb.Append(';');
            double ess=mass*mass/square;
            sb.Append(F(r1/mass)).Append(',').Append(F(r3/mass)).Append(',').Append(F(r5/mass)).Append(',').Append(F(ess));
            for(int i=0;i<t;i++)sb.Append(',').Append(F(pair[i]/mass));
            if(ess<N*0.5 && t<n-1){
                double step=mass/N,offset=Next()*step,acc=weights[0];int m=0;
                for(int j=0;j<N;j++){
                    double target=offset+j*step;
                    while(m+1<N && target>=acc)acc+=weights[++m];
                    Array.Copy(H,m*n,copy,j*n,t+1);
                }
                int[] temp=H;H=copy;copy=temp;
                for(int j=0;j<N;j++)weights[j]=1.0/N;
            }else{
                for(int j=0;j<N;j++)weights[j]/=mass;
            }
        }
        timer.Stop();
        using(Process self=Process.GetCurrentProcess())
            return F(timer.Elapsed.TotalSeconds)+"|"+self.PeakWorkingSet64.ToString()+"|"+sb.ToString();
    }
    static void Main(){
        System.Threading.Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;
        string line;
        while((line=Console.ReadLine())!=null)Console.WriteLine(Run(line));
    }
}
