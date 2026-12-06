#pragma once
// Evaluate the original VMD with Saba/Bullet and rasterize the posed triangle mesh.
#include <Saba/Model/MMD/PMXModel.h>
#include <Saba/Model/MMD/PMXFile.h>
#include <Saba/Model/MMD/MMDPhysics.h>
#include <Saba/Model/MMD/VMDAnimation.h>
#include <Saba/Model/MMD/VMDFile.h>
#include <Saba/Base/UnicodeUtil.h>
#include <btBulletDynamicsCommon.h>
#include <glm/glm.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <stdexcept>

using V = glm::vec3;
constexpr int width=416, height=284, fps=20;
constexpr float pi=3.141592654f;

float edge(V a,V b,float x,float y) {return (b.x-a.x)*(y-a.y)-(b.y-a.y)*(x-a.x);}

struct Camera {
    V right, up, eye, center;
    float scale;
    V project(V point) const {
        auto d=point-center;
        return {width*.5f+glm::dot(right,d)*scale,height*.5f-glm::dot(up,d)*scale,glm::dot(eye,d)};
    }
};

struct ViewBounds {
    glm::vec2 low{std::numeric_limits<float>::max()}, high{-std::numeric_limits<float>::max()};
    void include(const Camera& camera, V world){
        V relative=world-camera.center;
        glm::vec2 point(glm::dot(relative,camera.right),glm::dot(relative,camera.up));
        if(!std::isfinite(point.x)||!std::isfinite(point.y)) throw std::runtime_error("Non-finite posed mesh extent");
        low=glm::min(low,point); high=glm::max(high,point);
    }
};

class Canvas {
public:
    std::vector<unsigned char> rgb=std::vector<unsigned char>(width*height*3);
    std::vector<float> depths=std::vector<float>(width*height);
    void clear(){
        std::fill(depths.begin(),depths.end(),-std::numeric_limits<float>::infinity());
        for(int y=0;y<height;++y) for(int x=0;x<width;++x){
            auto i=(y*width+x)*3;
            int d=5*y/height;
            rgb[i]=236-d; rgb[i+1]=240-d; rgb[i+2]=239-d;
        }
    }
    void triangle(V a,V b,V c,V color) {
        auto area=edge(a,b,c.x,c.y);
        if(!std::isfinite(area) || std::abs(area)<.02f) return;
        int left=int(std::clamp(std::floor(std::min({a.x,b.x,c.x})),0.f,float(width-1)));
        int right=int(std::clamp(std::ceil(std::max({a.x,b.x,c.x})),0.f,float(width-1)));
        int top=int(std::clamp(std::floor(std::min({a.y,b.y,c.y})),0.f,float(height-1)));
        int bottom=int(std::clamp(std::ceil(std::max({a.y,b.y,c.y})),0.f,float(height-1)));
        for(int y=top;y<=bottom;++y) for(int x=left;x<=right;++x){
            float u=edge(b,c,x+.5f,y+.5f)/area,v=edge(c,a,x+.5f,y+.5f)/area,w=1-u-v;
            if(u<0 || v<0 || w<0) continue;
            int i=y*width+x;
            float z=u*a.z+v*b.z+w*c.z;
            if(z<=depths[i]) continue;
            depths[i]=z;
            for(int k=0;k<3;++k) rgb[3*i+k]=static_cast<unsigned char>(std::clamp(color[k],0.f,255.f));
        }
    }
};

using Face=std::array<unsigned,3>;
std::vector<Face> faces(saba::PMXModel& model) {
    auto bytes=static_cast<const unsigned char*>(model.GetIndices());
    std::vector<Face> result(model.GetIndexCount()/3);
    auto size=model.GetIndexElementSize();
    for(size_t i=0;i<result.size();++i) for(int k=0;k<3;++k){
        unsigned value=0;
        std::memcpy(&value,bytes+(i*3+k)*size,size);
        if(value>=model.GetVertexCount()) throw std::runtime_error("Invalid triangle index");
        result[i][k]=value;
    }
    return result;
}

float shade(V a,V b,V c, V eye){
    V n=glm::cross(b-a,c-a);
    float len=glm::length(n);
    if(len<1e-8f) return .8f;
    n/=len;
    if(glm::dot(n,eye)<0) n=-n;
    return .71f+.32f*std::max(0.f,glm::dot(n,V(-.48f,.67f,.56f)));
}

// Use the original Japanese controls when available. Otherwise bind real VMD keys
// directly to common FK names, including names longer than the VMD 15-byte field.
using Controllers=std::map<std::string,saba::VMDNodeController>;
Controllers aliasControllers(saba::PMXModel& model,const saba::VMDFile& file,int left,int right) {
    auto nodes=model.GetNodeManager();
    std::map<std::string,std::vector<std::string>> aliases={
        {"センター",{"Center","center","センタ","Root","root","Armature","Hips","hips"}},
        {"下半身",{"下半身","LowerBody","pelvis","Pelvis","Hips","hips"}},
        {"左足",{"LeftUpperLeg","UpperLeg_L","thigh.L","左大腿"}},{"右足",{"RightUpperLeg","UpperLeg_R","thigh.R","右大腿"}},
        {"左ひざ",{"LeftLowerLeg","LowerLeg_L","shin.L","左膝"}},{"右ひざ",{"RightLowerLeg","LowerLeg_R","shin.R","右膝"}}};
    Controllers controllers;
    std::vector<saba::MMDNode*> used;
    // Bind center first so its translation survives a single-root skeleton.
    for(auto name:{"センター","下半身","左足","右足","左ひざ","右ひざ"}){
        if(nodes->GetMMDNode(name)) continue;
        saba::MMDNode* target=nullptr;
        int selected=std::string(name)=="左足"?left:std::string(name)=="右足"?right:-1;
        if(selected>=0 && size_t(selected)<nodes->GetNodeCount()) target=nodes->GetMMDNode(size_t(selected));
        for(const auto& alt:aliases[name]) if(!target) target=nodes->GetMMDNode(alt);
        if(!target && std::string(name)=="センター"){
            for(size_t i=0;i<nodes->GetNodeCount();++i){
                auto n=nodes->GetMMDNode(i);
                if(!n->GetParent()){target=n;break;}
            }
        }
        if(!target || std::find(used.begin(),used.end(),target)!=used.end()) continue;
        auto& controller=controllers[name];
        controller.SetNode(target);used.push_back(target);
    }
    for(const auto& key:file.m_motions){
        auto iter=controllers.find(key.m_boneName.ToUtf8String());
        if(iter==controllers.end()) continue;
        saba::VMDNodeAnimationKey k;k.Set(key);iter->second.AddKey(k);
    }
    for(auto it=controllers.begin();it!=controllers.end();){
        if(it->second.GetKeys().empty()) it=controllers.erase(it);
        else {it->second.SortKeys();++it;}
    }
    return controllers;
}
