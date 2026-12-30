#include <dwg.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>

// LibreDWG 0.15 imports group 50 as obliqueness. Restore both fields by handle.
int main(int argc,char **argv){
    Dwg_Data d={0};
    if(argc<6 || (argc-3)%3)return 2;
    d.header.version=R_2018;
    int err=dxf_read_file(argv[1],&d);
    if(err>=DWG_ERR_CRITICAL)return 3;
    int count=0;
    for(unsigned int i=0;i<d.num_objects;i++){
        Dwg_Object *obj=&d.object[i];
        if(obj->fixedtype!=DWG_TYPE_DIMENSION_LINEAR)continue;
        for(int j=3;j<argc;j+=3){
            if(obj->handle.value!=strtoull(argv[j],NULL,16))continue;
            Dwg_Entity_DIMENSION_LINEAR *dim=obj->tio.entity->tio.DIMENSION_LINEAR;
            dim->dim_rotation=strtod(argv[j+1],NULL);
            dim->oblique_angle=strtod(argv[j+2],NULL);
            count++;
        }
    }
    if(count!=(argc-3)/3)return 4;
    d.header.version=R_2018;
    err=dwg_write_file(argv[2],&d);
    dwg_free(&d);
    return err>=DWG_ERR_CRITICAL?5:0;
}
